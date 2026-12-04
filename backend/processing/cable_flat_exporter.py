"""Mesh generation for VRML CableFlat procedural geometry."""

from __future__ import annotations

import math


def _length(vector):
    return math.sqrt(sum(value * value for value in vector))


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _subtract(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def _add(a, b):
    return tuple(a[i] + b[i] for i in range(3))


def _scale(vector, amount):
    return tuple(value * amount for value in vector)


def _normalize(vector):
    length = _length(vector)
    if length <= 1e-12:
        raise ValueError("CableFlat contains a zero-length direction vector")
    return _scale(vector, 1.0 / length)


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _interpolate_hermite(p0, p1, t0, t1, t):
    distance = _length(_subtract(p1, p0))
    d = (3.0 - 2.0 * t) * t * t
    a = 1.0 - d
    b = t * (1.0 - t) ** 2 * distance
    c = -(t * t) * (1.0 - t) * distance

    return tuple(
        a * p0[axis]
        + d * p1[axis]
        + b * t0[axis]
        + c * t1[axis]
        for axis in range(3)
    )



def _hermite_tangent(p0, p1, t0, t1, t):
    """Derivative of the distance-scaled cubic-Hermite centreline."""
    distance = _length(_subtract(p1, p0))
    m0 = _scale(t0, distance)
    m1 = _scale(t1, distance)

    h00 = 6.0 * t * t - 6.0 * t
    h01 = -6.0 * t * t + 6.0 * t
    h10 = 3.0 * t * t - 4.0 * t + 1.0
    h11 = 3.0 * t * t - 2.0 * t

    return tuple(
        h00 * p0[axis]
        + h01 * p1[axis]
        + h10 * m0[axis]
        + h11 * m1[axis]
        for axis in range(3)
    )


def _interpolate_vector(a, b, t):
    return tuple(
        a[axis] * (1.0 - t) + b[axis] * t
        for axis in range(3)
    )


def build_cable_flat_mesh(data):
    """Return (vertices, triangular_faces) from parsed CableFlat fields.

    CrossWidth and CrossHeight are treated as half-extents. This is an
    explicit provisional interpretation pending comparison with another
    independently verified CableFlat example.
    """
    points = data.get("points")
    tangents = data.get("tangents")
    orientations = data.get("cross_orientations")
    subdivisions = data.get("points_per_segment")
    width = data.get("cross_width")
    height = data.get("cross_height")

    if not isinstance(points, list) or len(points) < 2:
        raise ValueError("CableFlat requires at least two Points")
    if not isinstance(tangents, list) or len(tangents) != len(points):
        raise ValueError("CableFlat Points/Tangents count mismatch")
    if not isinstance(orientations, list) or len(orientations) != len(points):
        raise ValueError("CableFlat Points/CrossOrientations count mismatch")
    if (
        not isinstance(subdivisions, int)
        or isinstance(subdivisions, bool)
        or subdivisions < 1
    ):
        raise ValueError("CableFlat PointsPerSegment must be a positive integer")

    if not isinstance(width, (int, float)) or isinstance(width, bool):
        raise ValueError("CableFlat CrossWidth must be a finite positive number")
    if not math.isfinite(width) or width <= 0:
        raise ValueError("CableFlat CrossWidth must be a finite positive number")

    if not isinstance(height, (int, float)) or isinstance(height, bool):
        raise ValueError("CableFlat CrossHeight must be a finite positive number")
    if not math.isfinite(height) or height <= 0:
        raise ValueError("CableFlat CrossHeight must be a finite positive number")

    def checked_vectors(values, field_name):
        result = []
        for index, vector in enumerate(values):
            if not isinstance(vector, (list, tuple)) or len(vector) != 3:
                raise ValueError(
                    f"CableFlat {field_name}[{index}] must have three coordinates"
                )
            try:
                converted = tuple(float(value) for value in vector)
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(
                    f"CableFlat {field_name}[{index}] contains an invalid coordinate"
                ) from error
            if not all(math.isfinite(value) for value in converted):
                raise ValueError(
                    f"CableFlat {field_name}[{index}] contains a non-finite number"
                )
            result.append(converted)
        return result

    points = checked_vectors(points, "Points")
    tangents = checked_vectors(tangents, "Tangents")
    orientations = checked_vectors(orientations, "CrossOrientations")

    samples = []
    sample_tangents = []
    sample_orientations = []

    for segment in range(len(points) - 1):
        p0, p1 = points[segment:segment + 2]
        t0, t1 = tangents[segment:segment + 2]
        o0, o1 = orientations[segment:segment + 2]

        for step in range(subdivisions):
            t = step / subdivisions
            samples.append(_interpolate_hermite(p0, p1, t0, t1, t))
            sample_tangents.append(
                _hermite_tangent(p0, p1, t0, t1, t)
            )
            sample_orientations.append(_interpolate_vector(o0, o1, t))

    samples.append(points[-1])
    sample_tangents.append(tangents[-1])
    sample_orientations.append(orientations[-1])

    vertices = []
    half_width = float(width) / 2.0
    half_height = float(height) / 2.0

    previous_width_axis = None

    for centre, tangent_hint, orientation in zip(
        samples, sample_tangents, sample_orientations
    ):
        tangent = _normalize(tangent_hint)

        # Project the orientation into the plane perpendicular to the path.
        projected = _subtract(
            orientation,
            _scale(tangent, _dot(orientation, tangent)),
        )

        if _length(projected) <= 1e-10:
            if previous_width_axis is None:
                raise ValueError(
                    "CableFlat cross orientation is parallel to its tangent"
                )
            projected = previous_width_axis

        width_axis = _normalize(projected)

        if (
            previous_width_axis is not None
            and _dot(width_axis, previous_width_axis) < 0
        ):
            width_axis = _scale(width_axis, -1.0)

        height_axis = _normalize(_cross(tangent, width_axis))
        previous_width_axis = width_axis

        w = _scale(width_axis, half_width)
        h = _scale(height_axis, half_height)

        # Four corners in a consistent order around each cross-section.
        vertices.extend([
            _subtract(_subtract(centre, w), h),
            _add(_subtract(centre, h), w),
            _add(_add(centre, w), h),
            _add(_subtract(centre, w), h),
        ])

    faces = []
    ring_count = len(samples)

    for ring in range(ring_count - 1):
        first = ring * 4
        second = (ring + 1) * 4

        for corner in range(4):
            next_corner = (corner + 1) % 4
            a = first + corner + 1
            b = first + next_corner + 1
            c = second + next_corner + 1
            d = second + corner + 1
            faces.append((a, b, c))
            faces.append((a, c, d))

    # Close the two ends with triangular caps.
    first_ring = [1, 2, 3, 4]
    last_start = (ring_count - 1) * 4
    last_ring = [
        last_start + 1,
        last_start + 2,
        last_start + 3,
        last_start + 4,
    ]
    faces.extend([
        (first_ring[0], first_ring[2], first_ring[1]),
        (first_ring[0], first_ring[3], first_ring[2]),
        (last_ring[0], last_ring[1], last_ring[2]),
        (last_ring[0], last_ring[2], last_ring[3]),
    ])

    return vertices, faces


def export_cable_flat(data, output, label):
    """Write a CableFlat mesh as a Wavefront OBJ."""
    vertices, faces = build_cable_flat_mesh(data)

    with output.open("w", encoding="utf-8") as stream:
        stream.write(f"# Geometry: {label} (CableFlat)\n")
        for vertex in vertices:
            stream.write("v {:.9g} {:.9g} {:.9g}\n".format(*vertex))
        for face in faces:
            stream.write("f " + " ".join(map(str, face)) + "\n")

    return {"vertices": len(vertices), "faces": len(faces)}
