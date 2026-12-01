import os
import sys
import unittest
from collections import namedtuple
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main
Rect = namedtuple('Rect', 'left top right bottom')

class PublicReleaseTests(unittest.TestCase):
    def setUp(self):
        self.previous = dict(main.settings)
        main.settings.update(animation='wipe', hide_anim_ms=550, show_anim_ms=320)
        self.sc = main.Screen(Rect(0,0,2560,1440),1)
        self.sc.home={1:Rect(0,0,2560,576),2:Rect(0,0,2560,576)}
        self.sc.shape=dict(self.sc.home)
    def tearDown(self):
        main.settings.clear()
        main.settings.update(self.previous)
    def test_test_build_settings_migrate_without_losing_speed(self):
        for mode in ('window','slide'):
            settings=main.clean_settings({'animation':mode,'hide_anim_ms':300,'show_anim_ms':350})
            self.assertEqual(settings['animation'],'wipe')
            self.assertEqual(settings['hide_anim_ms'],300)
            self.assertEqual(settings['show_anim_ms'],350)
    def test_hide_and_reveal_never_move_the_windows(self):
        sc=self.sc
        with patch.object(main,'save_moved'), patch.object(main.time,'monotonic',return_value=0), patch.object(main.ww,'move') as move, patch.object(main.ww,'clip',return_value=True) as clip, patch.object(main.ww,'hide') as hide, patch.object(main.ww,'show_at'), patch.object(main.ww,'unclip'), patch.object(main.ww,'unfade'):
            sc.slide(True,0)
            sc.step_fade(.275)
            self.assertGreater(sc.vis,0)
            self.assertLess(sc.vis,1)
            sc.step_fade(.56)
            self.assertTrue(sc.parked)
            self.assertEqual(hide.call_count,2)
            clip.assert_any_call(1,2560,0)
            sc.slide(False,.6)
            sc.step_fade(.93)
            self.assertFalse(sc.hidden)
            self.assertFalse(sc.parked)
            self.assertEqual(sc.vis,1)
            move.assert_not_called()
    def test_reversing_wipe_starts_at_current_visibility(self):
        sc=self.sc
        with patch.object(main,'save_moved'), patch.object(main.time,'monotonic',return_value=0), patch.object(main.ww,'clip',return_value=True):
            sc.slide(True,0)
            sc.step_fade(.2)
            visibility=sc.vis
            sc.slide(False,.2)
            self.assertEqual(sc.fade[0],visibility)
            self.assertEqual(sc.fade[1],1)
    def test_disable_restores_effects_without_position_changes(self):
        sc=self.sc
        with patch.object(main,'save_moved'), patch.object(main.ww,'move') as move, patch.object(main.ww,'unclip') as unclip, patch.object(main.ww,'unfade'):
            sc.slide(True,0)
            sc.snap_home()
            self.assertFalse(sc.hidden)
            self.assertIsNone(sc.fade)
            self.assertEqual(sc.vis,1)
            self.assertEqual(unclip.call_count,2)
            move.assert_not_called()
    def test_old_fallback_disabled_does_not_disable_public_hiding(self):
        main.settings['instant_fallback']=False
        with patch.object(main,'save_moved'):
            self.sc.slide(True,0)
            self.assertTrue(self.sc.hidden)
            self.assertEqual(self.sc.fade[-1],'wipe')

if __name__=='__main__': unittest.main()
