import os
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main

class AcrylicTests(unittest.TestCase):
    def setUp(self):
        self.settings=dict(main.settings)
        self.sc=main.Screen(main.ww.Rect(0,0,2560,1440),1)
        self.sc.home={1:main.ww.Rect(0,0,2560,576),2:main.ww.Rect(0,0,2560,576)}
        self.sc.shape=dict(self.sc.home)
    def tearDown(self):
        main.settings.clear()
        main.settings.update(self.settings)
    def test_backdrop_is_not_partially_clipped_or_faded(self):
        sc=self.sc
        sc.vis=.5
        sc.hidden=True
        with patch.object(main.ww,'is_backdrop',side_effect=lambda h:h==2), patch.object(main.ww,'can_fade',return_value=False), patch.object(main.ww,'clip') as clip, patch.object(main.ww,'is_clipped',return_value=False), patch.object(main.ww,'unclip') as unclip, patch.object(main.ww,'set_alpha') as alpha:
            sc.apply_vis('fade')
            clip.assert_called_once_with(1,2560,28)
            unclip.assert_not_called()
            alpha.assert_not_called()
    def test_final_frame_hides_both_layers_in_one_group(self):
        sc=self.sc
        sc.hidden=True
        sc.fade=(1,0,0,.55,main.ease_in_out,'wipe')
        with patch.object(main,'save_moved'), patch.object(main.ww,'is_backdrop',side_effect=lambda h:h==2), patch.object(main.ww,'is_clipped',return_value=False), patch.object(main.ww,'clip') as clip, patch.object(main.ww,'hide_group') as hide:
            sc.step_fade(.6)
            hide.assert_called_once_with(sc.home)
            clip.assert_called_once_with(1,2560,0)
            self.assertTrue(sc.parked)
    def test_different_content_margins_share_one_screen_edge(self):
        sc=self.sc
        sc.home[2]=main.ww.Rect(0,10,2560,586)
        sc.vis=.5
        with patch.object(main.ww,'is_backdrop',return_value=False), patch.object(main.ww,'clip') as clip:
            sc.apply_vis('wipe')
            clip.assert_any_call(1,2560,33)
            clip.assert_any_call(2,2560,23)
    def test_partial_alpha_failure_rolls_back_every_layer(self):
        sc=self.sc
        sc.vis=.5
        with patch.object(main.ww,'can_fade',return_value=True), patch.object(main.ww,'set_alpha',side_effect=[True,False]), patch.object(main.ww,'is_backdrop',return_value=False), patch.object(main.ww,'unfade') as unfade, patch.object(main.ww,'clip') as clip:
            sc.apply_vis('fade')
            self.assertEqual(unfade.call_count,2)
            self.assertEqual(clip.call_count,2)
            self.assertEqual(sc.frame_mode,'wipe')

if __name__=='__main__':unittest.main()
