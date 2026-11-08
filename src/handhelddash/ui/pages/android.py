# SPDX-License-Identifier: LGPL-3.0-or-later
from handhelddash.ui.common import QTimer, json, tr

class AndroidPageMixin:
    def refresh_android(self):
        if getattr(self,'android_busy',False): return
        self.android_busy=True
        def update(raw):
            selected=self.android_combo.currentData(); self.android_parts=sorted(json.loads(raw),key=lambda p:p['label']!='userdata'); self.android_combo.blockSignals(True); self.android_combo.clear()
            for p in self.android_parts: self.android_combo.addItem(p['label'],p['label'])
            index=max(0,self.android_combo.findData(selected)); self.android_combo.setCurrentIndex(index); self.android_combo.blockSignals(False); self.describe_android(index)
        self.call('AndroidPartitions',[],update,finished=lambda *_:setattr(self,'android_busy',False))

    def describe_android(self,index):
        if not self.android_parts:
            self.android_label.setText('No Android partitions found'); self.android_swap.setEnabled(False); return
        if not 0 <= index < len(self.android_parts): return
        p=self.android_parts[index]
        self.android_swap.setVisible(p['label'] == 'userdata')
        swap=p.get('swap',{})
        self.android_swap.show_value(bool(swap.get('active')))
        self.android_swap.setEnabled(not p.get('busy') and bool(swap.get('active') or p.get('mounted') and swap.get('available')))
        if swap.get('available') or swap.get('active'):
            self.android_swap.setToolTip(f"swap.img · {swap.get('size',0)/2**30:.1f} GiB · "+tr('Used')+f" {swap.get('used',0)/2**30:.1f} GiB"+
                                        (' · '+tr('Priority')+f" {swap['priority']}" if swap.get('active') else ''))
        else: self.android_swap.setToolTip(tr('Mount Android userdata with an existing swap.img first'))
        self.android_timer.setInterval(1000 if p.get('busy') else 10000)
        self.android_mount.setText(tr('Mount read/write' if p['label'] == 'userdata' else 'Mount read-only'))
        self.android_mount.setEnabled(p['mountable'] and not p.get('busy') and not p.get('mounted'))
        if p['label'] == 'userdata':
            state = tr('Mounted' if p.get('mounted') else 'Not mounted')
            backend = tr('Unlock backend ready' if p.get('backend_ready') else 'Matching kernel, original keys and unlock backend required')
            self.android_label.setText('/sdcard → /mnt/android-data/media/0\n'+state+' · '+p.get('service_state','')+'\n'+backend+('\n'+p['error'] if p.get('error') else ''))
            return
        self.android_label.setText(f"{index+1} / {len(self.android_parts)} · {p.get('filesystem') or 'super logical partition'}\n"+(p['reason'] or 'Read-only mounting available'))

    def android_action(self,operation):
        label = self.android_combo.currentData()
        if label:
            if label == 'userdata': operation='mount-userdata' if operation == 'mount-android' else 'unmount-userdata'
            self.set(operation,[label])
        else: self.refresh_android()

    def set_android_swap(self,enabled):
        self.android_swap.setEnabled(False)
        self.set('userdata-swap',['on' if enabled else 'off'],
                 finished=lambda *_:QTimer.singleShot(300,self.refresh_android))

    def open_android(self):
        if self.android_combo.currentData() == 'userdata':
            part=next((p for p in self.android_parts if p['label'] == 'userdata'),{})
            if not part.get('mounted'): self.notify(tr('Not mounted')); return
            self.call('Set',['userdata-share',['userdata']],lambda _:self.start('xdg-open','/mnt/aynthor-android/userdata'))
        else:
            self.start('xdg-open','/mnt/aynthor-android/'+str(self.android_combo.currentData() or ''))
