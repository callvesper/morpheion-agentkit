"""Character-free two-bone sleeve built from the arm sections of body.solve."""
import numpy as np

from character_limbs import arm_path
from morpheion_core.core import check


def arm_piece(recipe, *, rings=32, blend=3):
    """Closed sleeve along arm_path; weights blend linearly around the elbow."""
    path, clearance = arm_path(recipe)
    rows = len(path)
    elbow = rows // 2
    check(type(rings) is int and 4 <= rings <= 256, '试片环点数需为 4–256')
    check(type(blend) is int and 0 < blend <= elbow, '试片权重过渡需在肩腕之间')
    t = np.arange(rings) * (2 * np.pi / rings)
    vertices = []
    for x, z, tilt, width, depth in path:
        up = 0.5 * width * np.cos(t)
        vertices.append(np.column_stack((x + up * np.cos(tilt), 0.5 * depth * np.sin(t),
                                         z + up * np.sin(tilt))))
    vertices = np.asarray(vertices).reshape(-1, 3)
    upper = np.clip((elbow + blend - np.arange(rows)) / (2.0 * blend), 0., 1.)
    weights = np.repeat(upper, rings)
    first = len(vertices)
    vertices = np.vstack((vertices, vertices[:rings].mean(0), vertices[-rings:].mean(0)))
    weights = np.r_[weights, 1.0, 0.0]
    faces = []
    for k in range(rows - 1):
        a, b = k * rings, (k + 1) * rings
        for j in range(rings):
            j2 = (j + 1) % rings
            faces.extend(((a + j, a + j2, b + j2), (a + j, b + j2, b + j)))
    last = (rows - 1) * rings
    for j in range(rings):
        j2 = (j + 1) % rings
        faces.extend(((first, j2, j), (first + 1, last + j, last + j2)))
    faces = np.asarray(faces)
    if volume(vertices, faces) < 0:
        faces = faces[:, ::-1]
    joints = dict(shoulder=[float(path[0, 0]), 0.0, float(path[0, 1])],
                  elbow=[float(path[elbow, 0]), 0.0, float(path[elbow, 1])],
                  wrist=[float(path[-1, 0]), 0.0, float(path[-1, 1])])
    return dict(v=vertices, f=faces, upper=weights, rings=rings, elbow=elbow,
                joints=joints, path=path, clearance=clearance)


def volume(points, triangles):
    """Signed volume of a closed triangle mesh; outward winding is positive."""
    a, b, c = np.asarray(points)[triangles].transpose(1, 0, 2)
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
