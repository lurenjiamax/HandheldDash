"""Thorch command adapter behind the hardware service contract."""
import json
import subprocess
from pathlib import Path
from handhelddash.services.contracts import HardwareBackend


class ThorchHardwareBackend(HardwareBackend):
    def __init__(self,device):
        self.device=device
        self.fan_status_command = 'status-json'

    @property
    def available(self):
        return bool(self.device.hardware_control and Path(self.device.hardware_control).is_file())

    @staticmethod
    def run(command,*args,timeout=25):
        result=subprocess.run([command,*map(str,args)],capture_output=True,text=True,timeout=timeout)
        if result.returncode: raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        return result.stdout.strip()

    def status(self):
        return json.loads(self.run(self.device.hardware_control,'status-json'))

    def set(self,operation,*values):
        self.run(self.device.hardware_control,'set',operation,*values)

    def fan_status(self):
        if not self.device.fan_control: return {}
        if self.fan_status_command == 'status-json':
            try:
                return json.loads(self.run(self.device.fan_control,'status-json',timeout=5))
            except (RuntimeError,ValueError):
                # Older BSP packages expose only the text status interface.
                raw = self.run(self.device.fan_control,'status',timeout=5)
                self.fan_status_command = 'status'
        else:
            raw = self.run(self.device.fan_control,'status',timeout=5)
        result = {}
        for line in raw.splitlines():
            key, separator, value = line.partition(':')
            if not separator or not value.strip(): continue
            value = value.strip()
            result[key.strip()] = int(value) if value.lstrip('-').isdigit() else value
        return result
