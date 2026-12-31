"""Regression fixtures with no head coordinates, image annotations or Blender imports."""

import unittest
import numpy as np

from morpheion_agentkit import shape_check, jaw_check
from morpheion_agentkit import inspect_surface as kernel
from morpheion_agentkit.depth import radial_sag


def patch(n=33, turn=0.0, slide=0.0, size=1.0, mode="smooth"):
    h = np.linspace(-10, 10, n)
    x, y = (a.ravel() for a in np.meshgrid(h, h))
    r = np.deg2rad(turn)
    u = x * np.cos(r) + y * np.sin(r) - slide
    z = 0.012 * x * x - 0.007 * y * y + 0.004 * x * y
    if mode == "fold":
        z += 0.085 * abs(u)
    if mode == "point":
        z[n * n // 2] += 0.36
    if mode == "short":
        z += 0.11 * abs(u) * np.exp(-0.4 * y * y - 0.08 * u * u)
    p = np.column_stack((x, y, z)) * size
    i = np.arange(n * n).reshape(n, n)[:-1, :-1].ravel()
    f = np.vstack([np.column_stack((i, i + 1, i + n)), np.column_stack((i + 1, i + n + 1, i + n))])
    return p, f


class TestGauges(unittest.TestCase):
    def test_radial_sag(self):
        p, f = patch(n=41)
        x, y, z = p.T
        for sign, label in [(-1, "各向凹"), (1, "各向凸"), (0, "含平向")]:
            z[:] = sign * 0.01 * (x * x + y * y)
            for r, row in zip([3, 4, 5], radial_sag(p, f, 8)):
                self.assertEqual(row["半跨mm"], r)
                self.assertEqual(row["有效方向"], 60)
                self.assertEqual(row["形态"], label)
                # Bounds include the linear interpolation error of the sampled paraboloid.
                np.testing.assert_allclose(row["弦高范围mm"], -sign * 0.01 * r**2, atol=0.00126)
        # A narrow positive lobe midway between the original four axes.
        a = np.deg2rad(21)
        z[:] = 0.01 * ((x * np.cos(a) + y * np.sin(a)) ** 2 - 0.94 * (x**2 + y**2))
        rows = radial_sag(p, f, 8)
        self.assertTrue(all(row["形态"] == "凹凸并存" for row in rows))
        self.assertAlmostEqual(rows[1]["极值方向度"][0], 21, delta=3)
        self.assertEqual(rows, radial_sag(p, f[::-1], 8))

    def test_radial_missing(self):
        p, f = patch()
        partial = radial_sag(p, f[(p[f, 0] < 4.9).all(1)], 8)
        self.assertEqual([row["有效方向"] for row in partial[:2]], [60, 60])
        self.assertEqual(partial[2]["形态"], "缺测")
        self.assertIn(0, partial[2]["缺测方向度"])
        doubled = np.vstack((p, p + [0, 0, 0.5]))
        for row in radial_sag(doubled, np.vstack((f, f + len(p))), 8):
            self.assertEqual(row["有效方向"], 0)
            self.assertNotIn("弦高范围mm", row)
            self.assertEqual(row["形态"], "缺测")

    def test_curve_hole_and_miss(self):
        p, f = patch()
        spec = dict(名称="起伏", 方向="Z", 量="起伏", 线=[[-5, 0, 5, 0]], 上下限=[0.299, 0.301])

        def read(p, f):
            return shape_check.diagnose(p, f, [spec])["起伏"]

        self.assertTrue(read(p, f)["通过"])
        self.assertTrue(read(-p[:, [0, 1, 2]], f)["通过"])
        for a, b in [(p + 50, f), (p, f[~(f == len(p) // 2).any(1)])]:
            result = read(a, b)
            self.assertFalse(result["通过"])
            self.assertEqual(result["缺测线"], 1)
        self.assertTrue(all(not d["通过"] and d["缺测点向"] for d in jaw_check.inspect(p, f).values()))

    def test_compatibility(self):
        import shape_check as cli
        import jaw_check as jaw

        self.assertIs(cli.diagnose, shape_check.diagnose)
        self.assertIs(jaw.measure, jaw_check.measure)


class TestSurface(unittest.TestCase):
    def test_moved_rotated_scaled(self):
        for angle, slide, scale, n in [(0, 0, 1, 33), (37, 2.13, 1.7, 49), (71, -2.7, 0.6, 41)]:
            p, f = patch(n, angle, slide, scale, "fold")
            shift = np.array([51, -202, 71])
            q = p[:, [2, 0, 1]] + shift
            before = q.copy()
            r = kernel.scan(q, f)
            np.testing.assert_array_equal(q, before)
            self.assertTrue(r["候选"])
            k = r["候选"][0]["点"]
            a = np.deg2rad(angle)
            self.assertLess(abs(p[k, :2] @ [np.cos(a), np.sin(a)] / scale - slide), 1.1)
            self.assertGreater(abs(np.dot(r["候选"][0]["横向"], [0, np.cos(a), np.sin(a)])), 0.8)

    def test_coverage(self):
        p, f = patch()
        protected = p[:, 0] < -5
        occluded = p[:, 0] > 6
        r = kernel.scan(p, f, protected=protected, occluded=occluded)
        self.assertFalse(r["候选"])
        self.assertEqual(sum(r["覆盖"].values()), len(p))
        self.assertEqual(r["覆盖"]["保护"], int(protected.sum()))
        self.assertEqual(r["覆盖"]["遮挡"], int(occluded.sum()))
        self.assertGreater(r["覆盖"]["采样不足"], 0)
        self.assertNotEqual(kernel.scan(p, f)["版本"], r["版本"])
        p[0, 1] += 0.1
        self.assertNotEqual(kernel.scan(p, f, protected=protected, occluded=occluded)["版本"], r["版本"])

    def test_layers_and_stale_id(self):
        p, f = patch(mode="point")
        p = np.vstack((p, p + [0, 0, 2]))
        f = np.vstack((f, f + len(p) // 2))
        a, b = kernel.restrictions(p, f, [], "Z")
        self.assertEqual(b.sum(), len(p) // 2)
        r = kernel.scan(p, f, protected=a, occluded=b)
        self.assertEqual(r["覆盖"]["遮挡"], len(p) // 2)
        self.assertEqual(kernel.issue(r, r["版本"] + "/J1")["点"], len(p) * 3 // 4)
        with self.assertRaises(ValueError):
            kernel.issue(r, "旧版/J1")
        with self.assertRaises(ValueError):
            kernel.issue(r, r["版本"] + "/J1000")
        with self.assertRaises(ValueError):
            kernel.restrictions(p, f, [[0, 0, 0, -1]])

    def test_topology(self):
        p, f = patch()
        r = kernel.scan(p, np.vstack([f, f[0]]))
        self.assertGreater(r["拓扑"]["多面共边"], 0)
        r = kernel.scan(p, np.delete(f, len(f) // 4, axis=0))
        self.assertGreater(r["拓扑"]["开口边"], 128)
        with self.assertRaises(ValueError):
            kernel.scan(p, f + 1)
        with self.assertRaises(ValueError):
            kernel.scan(p * np.nan, f)

    def test_cylinder_resolution(self):
        for n in (8,12,16,24,32,48):
            j,i=np.indices((21,n)).reshape(2,-1)
            a,b=i[:-n]+j[:-n]*n,(i[:-n]+1)%n+j[:-n]*n
            f=np.vstack([np.c_[a,b,b+n],np.c_[a,b+n,a+n]])
            p=np.c_[np.cos(i*2*np.pi/n),np.sin(i*2*np.pi/n),j*.4]
            r,h=kernel.scan(p,f,fields=True)
            self.assertTrue(h['valid'][n*10])
            self.assertEqual(r['覆盖']['超限'],0)
            # Add a continuous axial cut on the very same cylindrical mesh.
            p[i==0,0]+=.09
            r,h=kernel.scan(p,f,fields=True)
            self.assertTrue(r['候选'],n)

    def test_rigid_frame_and_remesh(self):
        p,f=patch(41,23,.4,mode="fold")
        rot=np.linalg.qr(np.array([[.3,.9,.08],[.23,.5,.8],[.1,.6,4]]))[0]
        q=p@rot+[33,65,-418]
        a,b=[kernel.scan(x,f,fields=True)[1] for x in (p,q)]
        np.testing.assert_allclose(a["angles"],b["angles"],atol=1e-7)
        r=kernel.compare_poses((p,f,0,a),(q,f,0,b))
        self.assertEqual(r["新增超限"]+r["回落"]+r["两档一致新增"],0)
        self.assertFalse(kernel.compare_poses((p,f,0,a),(q,f,1,b))["可比"])

    def test_known_angles(self):
        for degrees in (0.0, 1.5, 2.5, 5.0, 8.0):
            p, f = patch()
            p[:, 2] = np.tan(np.radians(degrees / 2)) * abs(p[:, 0])
            r, fields = kernel.scan(p, f, fields=True)
            np.testing.assert_allclose(fields["angles"][len(p) // 2], degrees, atol=1e-6)
            self.assertEqual(bool(r["两档一致点数"]), degrees > 2)

    def test_short_and_point(self):
        for mode in ("point", "short"):
            p, f = patch(mode=mode)
            r = kernel.scan(p, f)
            self.assertTrue(r["候选"])
            self.assertLess(np.linalg.norm(r["候选"][0]["位置mm"]), 1.6)


if __name__ == "__main__":
    unittest.main()
