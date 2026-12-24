"""Offline lifecycle checks: run real worker methods with a counting weight loader."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import app


class ShapeLoadingTests(unittest.TestCase):
    def setUp(self):
        self.loader = Mock(side_effect=lambda *_args, **_kwargs: Mock())
        self.volume = Mock()
        torch = Mock()
        pipelines = SimpleNamespace(Hunyuan3DDiTFlowMatchingPipeline=SimpleNamespace(
            from_pretrained=self.loader))
        self.enterContext(patch.dict(sys.modules, {
            "torch": torch, "hy3dshape.pipelines": pipelines,
            "torchvision_fix": SimpleNamespace(apply_fix=lambda: None),
        }))
        self.enterContext(patch.object(os, "chdir"))
        self.enterContext(patch.object(sys, "path", sys.path.copy()))
        self.enterContext(patch.object(app, "storage", self.volume))
        # Unwrap Modal's local class only: no deployment, network, weights or GPU.
        self.worker = app.Hunyuan3D._get_user_cls()()
        self.worker.load()

    def test_container_enter_does_not_load_weights_or_commit(self):
        self.loader.assert_not_called()
        self.volume.commit.assert_not_called()

    def test_first_multiview_skips_default_and_reuses_same_backend(self):
        shape = self.worker.get_shape("2mv")
        self.assertIs(self.worker.get_shape("2mv"), shape)
        self.loader.assert_called_once_with("tencent/Hunyuan3D-2mv", subfolder="hunyuan3d-dit-v2-mv")
        self.volume.commit.assert_called_once()

    def test_switch_discards_paint_and_round_trip_loads_only_requested_backends(self):
        first = self.worker.get_shape("2.1")
        self.assertIs(self.worker.get_shape("2.1"), first)
        self.worker.paint, self.worker.paint_config = object(), (6, 512)
        self.worker.get_shape("2mv")
        self.assertIsNone(self.worker.paint)
        self.assertIsNone(self.worker.paint_config)
        self.assertIsNot(self.worker.get_shape("2.1"), first)
        default = call(app.MODEL, subfolder="hunyuan3d-dit-v2-1")
        multi = call("tencent/Hunyuan3D-2mv", subfolder="hunyuan3d-dit-v2-mv")
        self.assertEqual(self.loader.call_args_list, [default, multi, default])

    def test_failed_switch_and_commit_leave_no_stale_backend(self):
        self.worker.get_shape("2.1")
        self.loader.side_effect = RuntimeError("load failed")
        with self.assertRaisesRegex(RuntimeError, "load failed"):
            self.worker.get_shape("2mv")
        self.assertIsNone(self.worker.shape_backend)
        self.loader.side_effect = lambda *_args, **_kw: Mock()
        self.volume.commit.side_effect = RuntimeError("commit failed")
        with self.assertRaisesRegex(RuntimeError, "commit failed"):
            self.worker.get_shape("2.1")
        self.assertIsNone(self.worker.shape_backend)
        self.assertIsNone(self.worker.shape)
        self.volume.commit.side_effect = None
        self.assertIsNotNone(self.worker.get_shape("2.1"))


if __name__ == "__main__":
    unittest.main()
