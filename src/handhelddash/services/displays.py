"""Screen dimming with exclusive touch inhibition and disconnect recovery."""
import threading
from handhelddash.services.runtime import DEVICE, NAME, STATE, InputDevice, Path, atomic_json, dbus, json, list_devices, logging


class DisplayService(dbus.service.Object):
    def backlight_status(self):
        with self.display_lock:
            lights = {}
            for role,node in DEVICE.backlights.items():
                folder = Path('/sys/class/backlight')/node
                try:
                    value = int((folder/'brightness').read_text())
                    maximum = int((folder/'max_brightness').read_text())
                    scale = (folder/'scale').read_text().strip() if (folder/'scale').exists() else ''
                except OSError:
                    continue
                lights[role] = {'value':value,'max':maximum,'scale':scale}
            supported = bool(DEVICE.brightness_match) and all(
                role in lights and lights[role]['scale']=='linear' and lights[role]['max']>0
                and 0 < factor <= 1 for role,factor in DEVICE.brightness_match.items())
            active = bool(self.prefs.get('brightness_match',False)) and supported
            percentages = dict(self.prefs.get('brightness_percentages',{}))
            for role,item in lights.items():
                factor = DEVICE.brightness_match.get(role,1) if active else 1
                previous = percentages.get(role)
                if isinstance(previous,(int,float)) and 0 <= previous <= 100 and round(item['max']*(previous/100)*factor)==item['value']:
                    item['percent'] = previous
                else:
                    item['percent'] = max(0,min(100,100*item['value']/max(1,item['max'])/factor))
                percentages[role] = item['percent']
            if percentages != self.prefs.get('brightness_percentages',{}):
                self.prefs['brightness_percentages'] = percentages
                atomic_json(STATE,self.prefs)
            return {'backlight':lights,'brightness_percentages':percentages,
                    'brightness_match_supported':supported,'brightness_match_active':active}

    def write_brightness(self,role,percent,matched):
        folder = Path('/sys/class/backlight')/DEVICE.backlights[role]
        maximum = int((folder/'max_brightness').read_text())
        factor = DEVICE.brightness_match.get(role,1) if matched else 1
        (folder/'brightness').write_text(str(round(maximum*(percent/100)*factor))+'\n')

    def match_brightness(self,enabled):
        with self.display_lock:
            status = self.backlight_status()
            if enabled and not status['brightness_match_supported']:
                raise ValueError('Matched brightness requires calibrated linear backlights')
            if self.screen_holds: raise ValueError('Restore the screens before changing brightness')
            if enabled == bool(self.prefs.get('brightness_match',False)): return
            original = {role:item['value'] for role,item in status['backlight'].items()}
            try:
                for role,item in status['backlight'].items():
                    self.write_brightness(role,round(item['percent']),enabled)
            except OSError:
                for role,value in original.items():
                    (Path('/sys/class/backlight')/DEVICE.backlights[role]/'brightness').write_text(str(value)+'\n')
                raise
            self.prefs['brightness_match'] = enabled
            self.prefs['brightness_percentages'] = {role:round(item['percent']) for role,item in status['backlight'].items()}

    def initialize_displays(self):
        self.display_lock = threading.RLock()
        self.screen_holds = {}
        self.screen_state_file = STATE.parent/'screen-restore.json'
        if self.screen_state_file.exists():
            saved = json.loads(self.screen_state_file.read_text())
            for role,value in saved.items():
                if role in DEVICE.backlights:
                    folder = Path('/sys/class/backlight')/DEVICE.backlights[role]
                    maximum = int((folder/'max_brightness').read_text())
                    (folder/'brightness').write_text(str(max(0,min(maximum,int(value)))))
            atomic_json(self.screen_state_file,{})
        self.bus.add_signal_receiver(self.screen_owner_changed,signal_name='NameOwnerChanged',
                                    dbus_interface='org.freedesktop.DBus',bus_name='org.freedesktop.DBus')

    def save_screen_restore(self):
        atomic_json(self.screen_state_file,{role:hold['brightness'] for role,hold in self.screen_holds.items()})

    @dbus.service.method(NAME,in_signature='sb',out_signature='s',sender_keyword='sender')
    def ScreenPower(self,role,visible,sender=None):
        self.authorize(sender)
        role = str(role)
        if role not in DEVICE.backlights or role not in DEVICE.touchscreens:
            raise ValueError('Screen and touchscreen mapping is unavailable')
        with self.display_lock:
            if visible:
                self.restore_screen(role)
            elif role not in self.screen_holds:
                folder = Path('/sys/class/backlight')/DEVICE.backlights[role]
                original = int((folder/'brightness').read_text())
                device = None
                try:
                    with self.touch_lock:
                        if DEVICE.touchscreens[role] == DEVICE.touchscreen: self.stop_touchpad()
                        for path in list_devices():
                            candidate = InputDevice(path)
                            if candidate.name == DEVICE.touchscreens[role]:
                                device = candidate; break
                            candidate.close()
                        if device is None: raise ValueError('Touchscreen is unavailable')
                        device.grab()
                    self.screen_holds[role] = {'owner':str(sender),'device':device,'brightness':original}
                    self.save_screen_restore()
                    (folder/'brightness').write_text('0\n')
                    if int((folder/'brightness').read_text()) != 0: raise ValueError('Screen rejected zero brightness')
                except Exception:
                    if role in self.screen_holds: self.restore_screen(role)
                    elif device is not None: device.close()
                    raise
            return json.dumps(list(self.screen_holds))

    def restore_screen(self,role):
        with self.display_lock:
            hold = self.screen_holds.get(role)
            if hold is None: return
            folder = Path('/sys/class/backlight')/DEVICE.backlights[role]
            (folder/'brightness').write_text(str(hold['brightness'])+'\n')
            hold['device'].close()  # Closing releases the exclusive evdev grab.
            del self.screen_holds[role]
            self.save_screen_restore()

    def restore_screens(self):
        with self.display_lock:
            for role in list(self.screen_holds):
                try: self.restore_screen(role)
                except OSError: logging.exception('Restore screen %s failed',role)

    def screen_owner_changed(self,name,previous,current):
        if current: return
        with self.display_lock:
            for role,hold in list(self.screen_holds.items()):
                if hold['owner'] == str(name):
                    try: self.restore_screen(role)
                    except OSError: logging.exception('Restore disconnected screen owner failed')
