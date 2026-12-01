"""VRML Transform resolution for HoseSplineFlow2 Objects arrays."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from backend.processing.hose_spline_exporter import HoseObject, _tokens


Vector = tuple[float, float, float]
Matrix = tuple[tuple[float, float, float, float], ...]


def _identity() -> Matrix:
    return (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )


def _multiply(a: Matrix, b: Matrix) -> Matrix:
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4))
        for r in range(4)
    )


def _translation(x: float, y: float, z: float) -> Matrix:
    return (
        (1.0, 0.0, 0.0, x),
        (0.0, 1.0, 0.0, y),
        (0.0, 0.0, 1.0, z),
        (0.0, 0.0, 0.0, 1.0),
    )


def _rotation(value: Iterable[float]) -> Matrix:
    x, y, z, angle = value
    length = math.sqrt(x * x + y * y + z * z)
    if length == 0.0 or angle == 0.0:
        return _identity()

    x, y, z = x / length, y / length, z / length
    c, s = math.cos(angle), math.sin(angle)
    t = 1.0 - c

    return (
        (t*x*x+c, t*x*y-s*z, t*x*z+s*y, 0.0),
        (t*x*y+s*z, t*y*y+c, t*y*z-s*x, 0.0),
        (t*x*z-s*y, t*y*z+s*x, t*z*z+c, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )


def _scale(value: Iterable[float]) -> Matrix:
    x, y, z = value
    return (
        (x, 0.0, 0.0, 0.0),
        (0.0, y, 0.0, 0.0),
        (0.0, 0.0, z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )


def _inverse_rotation(matrix: Matrix) -> Matrix:
    # Rotation matrices are orthogonal, so their inverse is their transpose.
    return tuple(
        tuple(matrix[c][r] if r < 3 and c < 3 else matrix[r][c]
              for c in range(4))
        for r in range(4)
    )


def _field(tokens: list[str], name: str, count: int,
           default: tuple[float, ...]) -> tuple[float, ...]:
    try:
        index = tokens.index(name)
    except ValueError:
        return default

    values = []
    for token in tokens[index + 1:index + 1 + count]:
        try:
            values.append(float(token))
        except ValueError as exc:
            raise ValueError(
                f"Invalid numeric value for Transform field {name}"
            ) from exc

    if len(values) != count:
        raise ValueError(f"Incomplete Transform field {name}")
    return tuple(values)


def _transform_matrix(source: str) -> Matrix:
    tokens = _tokens(source)

    # Accept either "Transform { ... }" or "DEF name Transform { ... }".
    try:
        transform_index = tokens.index("Transform")
    except ValueError as exc:
        raise ValueError("Object entry is not a Transform") from exc

    fields = tokens[transform_index + 2:]

    translation = _field(fields, "translation", 3, (0.0, 0.0, 0.0))
    rotation = _field(fields, "rotation", 4, (0.0, 0.0, 1.0, 0.0))
    center = _field(fields, "center", 3, (0.0, 0.0, 0.0))
    scale = _field(fields, "scale", 3, (1.0, 1.0, 1.0))
    scale_orientation = _field(
        fields, "scaleOrientation", 4, (0.0, 0.0, 1.0, 0.0)
    )

    so = _rotation(scale_orientation)
    so_inverse = _inverse_rotation(so)

    # VRML Transform: T * C * R * SO * S * SO^-1 * C^-1
    result = _translation(*translation)
    result = _multiply(result, _translation(*center))
    result = _multiply(result, _rotation(rotation))
    result = _multiply(result, so)
    result = _multiply(result, _scale(scale))
    result = _multiply(result, so_inverse)
    result = _multiply(result, _translation(*(-v for v in center)))
    return result


@dataclass(frozen=True)
class TransformFrame:
    matrix: Matrix

    def transform_point(self, point: Vector) -> Vector:
        x, y, z = point
        m = self.matrix
        return (
            m[0][0]*x + m[0][1]*y + m[0][2]*z + m[0][3],
            m[1][0]*x + m[1][1]*y + m[1][2]*z + m[1][3],
            m[2][0]*x + m[2][1]*y + m[2][2]*z + m[2][3],
        )

    def transform_vector(self, vector: Vector) -> Vector:
        x, y, z = vector
        m = self.matrix
        return (
            m[0][0]*x + m[0][1]*y + m[0][2]*z,
            m[1][0]*x + m[1][1]*y + m[1][2]*z,
            m[2][0]*x + m[2][1]*y + m[2][2]*z,
        )


IDENTITY_FRAME = TransformFrame(_identity())


def resolve_hose_object_frames(objects: list[HoseObject]) -> list[TransformFrame]:
    """Resolve one transform frame for each Objects entry, preserving slots."""
    definitions: dict[str, TransformFrame] = {}

    # First pass allows USE entries to refer to definitions appearing later.
    for item in objects:
        if item.kind != "Transform":
            if item.kind == "USE":
                continue
            raise ValueError(
                f"Unsupported HoseSplineFlow2 Objects node type: {item.kind}"
            )

        frame = (
            TransformFrame(_transform_matrix(item.source))
            if item.source.strip()
            else IDENTITY_FRAME
        )
        if item.reference:
            if item.reference in definitions:
                raise ValueError(
                    f"Duplicate Transform DEF in hose Objects: {item.reference}"
                )
            definitions[item.reference] = frame

    frames: list[TransformFrame] = []
    for item in objects:
        if item.kind == "USE":
            if not item.reference or item.reference not in definitions:
                raise ValueError(
                    f"Unresolved Transform USE in hose Objects: {item.reference}"
                )
            frames.append(definitions[item.reference])
        elif item.kind == "Transform":
            if item.reference:
                frames.append(definitions[item.reference])
            else:
                frames.append(
                    TransformFrame(_transform_matrix(item.source))
                    if item.source.strip()
                    else IDENTITY_FRAME
                )
        else:
            raise ValueError(
                f"Unsupported HoseSplineFlow2 Objects node type: {item.kind}"
            )

    return frames
