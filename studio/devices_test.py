"""Selection and failure modes, without rendering or touching a saved profile."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from devices import devices


def device(kind, name):
    return SimpleNamespace(type=kind, id=name, name=name, use=False)


class DeviceSelection(unittest.TestCase):
    def setUp(self):
        self.scene = SimpleNamespace(render=SimpleNamespace(engine="CYCLES"),
                                     cycles=SimpleNamespace(device="GPU"))
        self.cpu = device("CPU", "Processor")
        self.cuda = device("CUDA", "RTX 4070")
        self.local = device("CUDA", "RTX 3060 Laptop GPU")
        self.other = device("OPTIX", "RTX 4070")
        self.other.use = True
        self.online = [self.cuda, self.cpu]
        self.queries = []
        self.pref = SimpleNamespace(devices=[self.cpu, self.cuda, self.local, self.other],
                                    compute_device_type="NONE", get_devices_for_type=self.query)
        addon = SimpleNamespace(preferences=self.pref)
        prefs = SimpleNamespace(addons={"cycles": addon})
        bpy = SimpleNamespace(context=SimpleNamespace(preferences=prefs))
        mock = patch.dict("sys.modules", bpy=bpy)
        mock.start()
        self.addCleanup(mock.stop)

    def query(self, backend):
        self.queries.append(backend)
        return [d for d in self.online if d.type in (backend, "CPU")]

    def test_available_cuda_only(self):
        self.local.use = True  # stale device left in Blender preferences
        self.assertEqual(devices(self.scene), [("CPU", "Processor"), ("CUDA", "RTX 4070")])
        self.assertEqual(self.pref.compute_device_type, "CUDA")
        self.assertEqual(self.scene.cycles.device, "GPU")
        self.assertFalse(self.local.use)
        self.assertFalse(self.other.use)
        self.online.append(self.local)
        self.assertEqual(devices(self.scene), [("CPU", "Processor"), ("CUDA", self.local.name)])
        self.assertEqual(self.queries, ["CUDA", "CUDA"])

    def test_explicit_cpu_without_cuda_and_worker_reuse(self):
        self.online = [self.cpu]
        self.assertEqual(devices(self.scene, "cpu"), [("CPU", "Processor")])
        self.assertEqual(self.queries, ["CPU"])
        self.assertEqual(self.pref.compute_device_type, "NONE")
        self.assertEqual(self.scene.cycles.device, "CPU")
        self.assertFalse(self.other.use)
        self.online.append(self.cuda)
        self.assertEqual(devices(self.scene), [("CPU", "Processor"), ("CUDA", self.cuda.name)])
        self.assertEqual(self.scene.cycles.device, "GPU")

    def test_no_silent_switch(self):
        for self.online in ([self.cpu], [self.cuda], []):
            with self.assertRaisesRegex(ValueError, "--quick.*--device cpu"):
                devices(self.scene)
        self.assertEqual(self.queries, ["CUDA"] * 3)
        with self.assertRaisesRegex(ValueError, "Cycles CPU"):
            devices(self.scene, "cpu")
        with self.assertRaises(ValueError):
            devices(self.scene, "unsupported")
        self.scene.render.engine = "BLENDER_WORKBENCH"
        with self.assertRaises(ValueError):
            devices(self.scene)

    def test_backend_not_compiled(self):
        def missing(backend):
            raise TypeError("unsupported backend")

        self.pref.get_devices_for_type = missing
        with self.assertRaisesRegex(ValueError, "--quick"):
            devices(self.scene)
        self.assertEqual(self.scene.cycles.device, "GPU")
