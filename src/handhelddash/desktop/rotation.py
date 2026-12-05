"""Session rotation service client; never writes compositor policies directly."""
import json
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusMessage, QDBusPendingCallWatcher, QDBusPendingReply
from handhelddash.protocol import ROTATION_SERVICE, ROTATION_PATH


class RotationClient(QObject):
    changed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self,session,parent=None):
        super().__init__(parent)
        self.session=session; self.watchers=set(); self.pending=False
        self.state={'available':False}; self.revision=0; self.generation=0
        session.connect(ROTATION_SERVICE,ROTATION_PATH,ROTATION_SERVICE,'StateChanged',self.receive)
        session.interface().serviceOwnerChanged.connect(self.owner_changed)

    @pyqtSlot(str)
    def receive(self,raw):
        try:
            state=json.loads(raw)
            if not isinstance(state,dict) or type(state.get('available')) is not bool: raise ValueError()
            if state['available'] and (type(state.get('automatic')) is not bool or
                    type(state.get('busy')) is not bool or
                    state.get('rotation') not in (0,90,180,270) or
                    state.get('requestedRotation') not in (0,90,180,270)):
                raise ValueError()
        except (ValueError,TypeError):
            self.state={'available':False,'error':'Invalid rotation service response'}
        else:
            self.state=state
        self.revision+=1; self.changed.emit(self.state)

    def owner_changed(self,name,old,new):
        if name!=ROTATION_SERVICE: return
        self.generation+=1; self.pending=False
        self.state={'available':False}; self.changed.emit(self.state)
        if new: self.refresh()

    def refresh(self):
        self.request('GetState')

    def set_automatic(self,enabled):
        if type(enabled) is bool: self.request('SetAutomatic',[enabled])

    def set_rotation(self,degrees):
        if type(degrees) is int and degrees in (0,90,180,270): self.request('SetRotation',[degrees])

    def request(self,method,args=None):
        if self.pending: return
        self.pending=True; self.changed.emit(self.state)
        generation,revision=self.generation,self.revision
        message=QDBusMessage.createMethodCall(ROTATION_SERVICE,ROTATION_PATH,ROTATION_SERVICE,method)
        message.setArguments(args or [])
        watcher=QDBusPendingCallWatcher(self.session.asyncCall(message,6000),self)
        self.watchers.add(watcher)
        def done(w):
            reply=QDBusPendingReply(w).reply(); self.watchers.discard(w); w.deleteLater()
            if generation!=self.generation: return
            self.pending=False
            if reply.type()==QDBusMessage.MessageType.ErrorMessage:
                if method=='GetState' or reply.errorName().endswith(('.Unavailable','.ServiceUnknown','.NameHasNoOwner')):
                    self.state={'available':False,'error':reply.errorMessage()}
                self.changed.emit(self.state)
                if method!='GetState':
                    self.failed.emit(reply.errorMessage())
                    if self.state.get('available'): self.refresh()
                return
            if revision==self.revision:
                arguments=reply.arguments()
                self.receive(str(arguments[0]) if arguments else '{}')
            else:
                self.changed.emit(self.state)
        watcher.finished.connect(done)
