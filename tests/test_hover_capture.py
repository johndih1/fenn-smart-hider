import os
import sys
import unittest
from collections import namedtuple
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main
from capture import ScreenshotGuard
Rect = main.ww.Rect

class HoverTests(unittest.TestCase):
    def setUp(self):
        self.settings = dict(main.settings)
        main.settings.update(stay_ms=3000, keep_for_media=False, enabled=True)
        self.sc = main.Screen(Rect(0,0,2560,1440),1)
        self.sc.home = {1: Rect(0,0,2560,576)}
        self.sc.shape = dict(self.sc.home)
        self.sc.min_h = {1:576}  # expanded panel and pill share a fixed host size
    def tearDown(self):
        main.settings.clear()
        main.settings.update(self.settings)
    def test_hover_holds_for_minutes_then_full_timer_starts_on_leave(self):
        sc=self.sc
        for now in (0,3,30,180):
            self.assertTrue(sc.hold_for_use(True,now))
        self.assertTrue(sc.hold_for_use(False,181))
        self.assertEqual(sc.revealed_until,184)
        self.assertTrue(sc.hold_for_use(False,183.99))
        self.assertFalse(sc.hold_for_use(False,184))
    def test_reentry_restarts_full_leave_delay(self):
        sc=self.sc
        sc.hold_for_use(True,0)
        sc.hold_for_use(False,1)
        sc.hold_for_use(True,3.9)
        self.assertTrue(sc.hold_for_use(True,30))
        sc.hold_for_use(False,31)
        self.assertEqual(sc.revealed_until,34)
    def test_native_hover_detects_side_of_fixed_size_open_panel(self):
        with patch.object(main.ww,'pointer_on_fenn',return_value=True):
            self.assertFalse(self.sc.expanded())
            self.assertTrue(self.sc.pointer_on_notch(self.sc.zone(),900,200))
    def test_transparent_background_or_another_monitor_is_not_hover(self):
        with patch.object(main.ww,'pointer_on_fenn',return_value=False):
            self.assertFalse(self.sc.pointer_on_notch(self.sc.zone(),900,200))
        with patch.object(main.ww,'pointer_on_fenn',return_value=True):
            self.assertFalse(self.sc.pointer_on_notch(self.sc.zone(),3000,200))
    def test_tick_does_not_hide_at_stay_timeout_while_using_side_of_panel(self):
        sc=self.sc
        under=main.ww.Win(9,99,'browser.exe','Browser',sc.monitor)
        with patch.dict(main.screens,{sc.monitor:sc},clear=True), patch.object(main,'track'), patch.object(main,'window_under',return_value=under), patch.object(main.ww,'snapshot',return_value=[]), patch.object(main.ww,'cursor',return_value=(900,200)), patch.object(main.ww,'pointer_on_fenn',return_value=True), patch.object(main.ww,'monitor_above',return_value=False), patch.object(main.capture_guard,'active',return_value=False), patch.object(main,'update_status'), patch.object(main.app,'retime'), patch.object(main.time,'monotonic',return_value=100), patch.object(sc,'slide') as slide:
            sc.revealed_until=3
            main.tick()
            self.assertTrue(sc.using)
            slide.assert_called_once_with(False,100)
    def test_capture_cancels_partial_hide_and_keeps_full_hide_hidden(self):
        sc=self.sc
        sc.hidden=True
        sc.vis=.5
        sc.fade=(1,0,0,.55,main.ease_in_out,'wipe')
        with patch.dict(main.screens,{sc.monitor:sc},clear=True), patch.object(main.capture_guard,'active',return_value=True), patch.object(main.time,'monotonic',return_value=100), patch.object(sc,'clear_effects') as clear, patch.object(main,'save_moved'), patch.object(main.app,'retime'), patch.object(main.ww,'snapshot') as scan:
            main.tick()
            clear.assert_called_once()
            self.assertFalse(sc.hidden)
            self.assertEqual(sc.vis,1)
            scan.assert_not_called()
            sc.hidden,sc.parked,sc.vis=True,True,0
            clear.reset_mock()
            main.tick()
            clear.assert_not_called()
            self.assertTrue(sc.hidden)
            self.assertTrue(sc.parked)

class CaptureTests(unittest.TestCase):
    def test_chord_arms_before_s_then_detects_overlay(self):
        keys=[False,False]
        overlay=[False]
        g=ScreenshotGuard(lambda:tuple(keys),lambda:overlay[0])
        keys[0]=True
        g.poll(0)
        self.assertTrue(g.active(.01))
        keys[1]=True
        g.poll(.2)
        overlay[0]=True
        g.poll(.4)
        g.poll(30)
        self.assertTrue(g.active(30))
        overlay[0]=False
        keys[:]=False,False
        g.poll(31)
        self.assertTrue(g.active(31.1))
        self.assertFalse(g.active(31.31))
    def test_shortcut_without_overlay_expires_instead_of_sticking(self):
        g=ScreenshotGuard(lambda:(True,True),lambda:False)
        g.poll(0)
        g.poll(3)
        self.assertFalse(g.active(3))
    def test_disabled_protection_does_not_read_keys_and_reenable_works(self):
        enabled=[False]
        def keys():
            if not enabled[0]: raise AssertionError('disabled watcher read keys')
            return True,True
        g=ScreenshotGuard(keys,lambda:False,lambda:enabled[0])
        g.poll(0)
        self.assertFalse(g.active(0))
        enabled[0]=True
        g.poll(1)
        self.assertTrue(g.active(1))
        enabled[0]=False
        g.poll(2)
        self.assertFalse(g.active(2))
    def test_stop_clears_thread_reference(self):
        g=ScreenshotGuard(lambda:(False,False),lambda:False)
        g.start()
        self.assertIsNotNone(g.thread)
        g.stop()
        self.assertIsNone(g.thread)

if __name__=='__main__': unittest.main()
