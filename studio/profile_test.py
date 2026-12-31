"""Independent synthetic tests, no character data."""

import numpy as np

from morpheion_agentkit.profile_field import crossings, field, segments

controls = np.arange(8.0)[:, None]
t = np.linspace(1, 6, 501)
np.testing.assert_allclose(field(t, controls)[:, 0], t)
assert field(t, controls.ravel()).shape == t.shape
np.testing.assert_allclose(field(t, controls.ravel()), t)
assert np.ndim(field(3.0, controls.ravel())) == 0
np.testing.assert_allclose(field([-1, 100], [3.0]), [3, 3])
np.testing.assert_allclose(
    field(t[:8].reshape(2, 4), np.stack([controls, -controls], axis=1))[..., 1, 0],
    -t[:8].reshape(2, 4),
)
np.testing.assert_raises(ValueError, field, t, [])
v = np.array([[0.0, 0, -1], [2, 0, 1], [0, 2, 1]])
vertices = np.vstack([v, v + [4, 0, 0]])
f = np.array([[0, 1, 2], [3, 4, 5]])
np.testing.assert_allclose(
    segments(vertices, f, vertices[:, 2]),
    [[[1, 0, 0], [0, 1, 0]], [[5, 0, 0], [4, 1, 0]]],
)
assert segments(vertices, f, vertices[:, 2] - 2).shape == (0, 2, 3)
print("两条开链、空剖面和线性控制场复验通过")

np.testing.assert_allclose(
    crossings([[[0, 0], [2, 2]], [[0, 2], [2, 0]], [[2, 2], [3, 2]]]), [[1, 1]]
)
