"""Serialize KWin commands without routing them through global shortcuts."""
import json
import logging
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from PyQt6.QtCore import QObject, QTimer, QStandardPaths
from PyQt6.QtDBus import QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply


def script_path(name: str) -> Path:
    return Path(__file__).parent/'scripts'/name


class KWinScripts(QObject):
    name = 'handhelddash-runtime'
    legacy = ('aynthor-placement','aynthor-touchpad-focus','aynthor-tasks',
              'aynthor-move','aynthor-activate','handhelddash-swap')

    def __init__(self, session, notify, parent=None):
        super().__init__(parent)
        self.session, self.notify = session, notify
        self.parameters = {}; self.queue = {}; self.pending = set()
        self.ready = False; self.loading = False; self.active = None; self.serial = 0
        self.instance = uuid.uuid4().hex
        self.resident_name = None; self.candidate_name = None; self.cleaned = False
        self.reservations = []; self.occupied_paths = set()
        self.state_file = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation))/'handhelddash-kwin-scripts.json'
        try:
            self.stale_names = [name for name in json.loads(self.state_file.read_text())
                                if isinstance(name,str) and name.startswith(self.name+'-')]
        except (OSError,ValueError,TypeError): self.stale_names = []
        self.previous_window = ''; self.touchpad_active = False; self.panel_requested = False
        self.timeout = QTimer(self); self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.failed)
        session.interface().serviceOwnerChanged.connect(self.owner_changed)

    def call(self, service, path, interface, method, args, callback):
        generation = self.active.get('token') if self.active else None
        message = QDBusMessage.createMethodCall(service, path, interface, method)
        message.setArguments(args)
        watcher = QDBusPendingCallWatcher(self.session.asyncCall(message, 2000), self)
        self.pending.add(watcher)
        def done(w):
            reply = QDBusPendingReply(w).reply()
            self.pending.discard(w); w.deleteLater()
            if generation is not None and (self.active is None or self.active.get('token') != generation): return
            if reply.type() == QDBusMessage.MessageType.ErrorMessage:
                if generation is None: self.notify(reply.errorMessage())
                else: self.failed(reply.errorMessage())
                return
            callback(reply.arguments())
        watcher.finished.connect(done)

    def manager_call(self, method, args, callback):
        self.call('org.kde.KWin', '/Scripting', 'org.kde.kwin.Scripting', method, args, callback)

    def ensure_loaded(self):
        if self.loading or self.active is None: return
        self.loading = True
        self.candidate_name = self.name+'-'+self.instance+'-'+str(self.serial)
        candidate = self.candidate_name
        generation = self.active['token']
        cleanup = [*self.legacy, self.name, *self.stale_names] if not self.cleaned else []
        if self.resident_name: cleanup.append(self.resident_name)
        names = iter(dict.fromkeys(cleanup))
        self.timeout.start(6000)
        def unload(_=None):
            name = next(names, None)
            if name is not None:
                # KWin assigns IDs from scripts.size(). Wait for deleteLater()
                # to finish before another load can reuse an exported object path.
                def wait_gone():
                    if self.active is None or self.active['token'] != generation: return
                    self.manager_call('isScriptLoaded',[name],checked)
                def checked(args):
                    if args and args[0]: QTimer.singleShot(25,wait_gone)
                    else:
                        if self.resident_name == name: self.resident_name = None
                        unload()
                self.manager_call('unloadScript', [name],lambda _:wait_gone())
            else:
                self.cleaned = True; self.stale_names = []; self.remember_names()
                load_available()
        def load_available():
            self.call('org.kde.KWin','/Scripting','org.freedesktop.DBus.Introspectable','Introspect',[],inspected)
        def inspected(args):
            try:
                self.occupied_paths = {node.attrib['name'] for node in ET.fromstring(str(args[0])).findall('node')}
            except (ET.ParseError, IndexError, KeyError) as error:
                self.failed('Cannot inspect KWin script paths: '+str(error)); return
            self.manager_call('loadScript',[str(script_path('kwin.js')),self.candidate_name],loaded)
        def loaded(args):
            if not args or int(args[0]) < 0:
                self.failed('Cannot load KWin runtime'); return
            if 'Script'+str(int(args[0])) in self.occupied_paths:
                # KWin can retain sparse IDs. Reserve the colliding slot without
                # running it; loading again advances to an unused exported path.
                self.reservations.append(self.candidate_name)
                if len(self.reservations) >= 32:
                    self.failed('Too many occupied KWin script paths'); return
                self.candidate_name = candidate+'-slot-'+str(len(self.reservations))
                self.remember_names(); load_available(); return
            self.call('org.kde.KWin', '/Scripting/Script'+str(int(args[0])),
                      'org.kde.kwin.Script', 'run', [], lambda _:None)
        unload()

    def remember_names(self):
        if self.state_file is None: return
        try:
            stage = self.state_file.with_suffix('.new')
            stage.write_text(json.dumps([*self.reservations,*[name for name in (self.resident_name,self.candidate_name) if name]]))
            stage.replace(self.state_file)
        except OSError as error:
            logging.warning('Cannot save KWin cleanup state: %s',error); self.state_file = None

    def started(self):
        self.ready = True

    def failed(self, message='KWin command timed out'):
        candidate = self.candidate_name; self.candidate_name = None
        self.timeout.stop(); self.loading = False; self.ready = False; self.active = None
        self.queue.clear()
        if candidate: self.manager_call('unloadScript',[candidate],lambda _:None)
        self.remember_names()
        self.notify(str(message))

    def owner_changed(self, name, old, new):
        if name != 'org.kde.KWin': return
        self.timeout.stop(); self.ready = False; self.loading = False; self.active = None
        self.resident_name = None; self.candidate_name = None; self.reservations = []
        self.cleaned = False; self.stale_names = []; self.remember_names()
        if new and self.parameters:
            for key, value in self.parameters.items(): self.queue[key] = value
            self.flush()

    def stop(self, name: str):
        self.manager_call('unloadScript', ['handhelddash-touchpad-escape'], lambda _:None)
        self.start(name, {'operation':'touchpad-stop'})

    def start(self, name: str, parameters: dict):
        if parameters['operation']=='touchpad':
            def loaded(args):
                if args and int(args[0])>=0:
                    self.call('org.kde.KWin','/Scripting/Script'+str(int(args[0])),
                              'org.kde.kwin.Script','run',[],lambda _:None)
            self.manager_call('unloadScript',['handhelddash-touchpad-escape'],
                lambda _:self.manager_call('loadScript',[str(script_path('touchpad.js')),'handhelddash-touchpad-escape'],loaded))
        self.parameters[name] = parameters
        self.queue[name] = parameters
        if parameters['operation'] in ('touchpad','touchpad-stop'):
            self.touchpad_active = parameters['operation'] == 'touchpad'
        if parameters['operation'] in ('panel-show','panel-hide'):
            self.panel_requested = parameters['operation'] == 'panel-show'
        self.flush()
        return True

    def flush(self):
        if self.loading or self.active is not None or not self.queue: return
        key = next(iter(self.queue)); parameters = self.queue.pop(key)
        placement = next((p for p in self.parameters.values() if p['operation']=='placement'), {})
        self.serial += 1
        self.active = dict(parameters, serial=self.serial, token=self.instance+':'+str(self.serial), preferences=placement,
                           touchpadActive=self.touchpad_active, panelRequested=self.panel_requested,
                           previousWindow=self.previous_window)
        self.ensure_loaded()

    def command(self):
        return json.dumps(self.active or {})

    def completed(self, result):
        if self.active is None or self.active['serial'] != result.get('serial') or self.active['token'] != result.get('token'): return
        self.resident_name = self.candidate_name; self.candidate_name = None
        self.previous_window = str(result.get('previousWindow') or '')
        self.timeout.stop(); self.loading = False; self.ready = True; self.active = None
        self.remember_names()
        if result.get('error'): self.notify(str(result['error']))
        QTimer.singleShot(0, self.flush)
