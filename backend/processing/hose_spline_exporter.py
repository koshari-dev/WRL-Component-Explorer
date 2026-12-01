"""Parser and static spline sampler for proprietary HoseSplineFlow2 nodes."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HoseObject:
    """One entry in the HoseSplineFlow2 Objects array."""

    kind: str
    reference: str | None = None
    source: str = ""


@dataclass
class HoseSpline:
    component_id: str
    objects: list[HoseObject] = field(default_factory=list)
    points: list[tuple[float, float, float]] = field(default_factory=list)
    tangents: list[tuple[float, float, float]] = field(default_factory=list)
    spine_curvature: float = 1.0
    points_per_segment: int = 10
    wire_diameter: float = 0.01
    cross_quality: int = 8
    use_intermediate_tangents: bool = True
    has_flow: bool = False
    flow_diameter: float = 0.0
    is_bubble: bool = False
    num_of_items: int = 0
    flow_cycle_time: float = 0.0
    invert_flow: bool = False
    flow_color: tuple[float, float, float] | None = None
    flow_transparency: float = 0.0


_TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|'
    r'-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|'
    r'[A-Za-z_][A-Za-z0-9_():-]*|'
    r'[{}\[\],]'
)


def _tokens(text: str) -> list[str]:
    """Tokenize VRML-like source while ignoring comments and whitespace."""
    cleaned = re.sub(r'(?m)#.*$', '', text)
    return _TOKEN.findall(cleaned)


def _matching(tokens: list[str], start: int, opening: str, closing: str) -> int:
    depth = 0
    for index in range(start, len(tokens)):
        if tokens[index] == opening:
            depth += 1
        elif tokens[index] == closing:
            depth -= 1
            if depth == 0:
                return index
    raise ValueError(f"Unclosed {opening} block")


def _field_tokens(tokens: list[str], name: str) -> list[str] | None:
    for index, token in enumerate(tokens[:-1]):
        if token != name:
            continue
        if tokens[index + 1] != "[":
            continue
        end = _matching(tokens, index + 1, "[", "]")
        return tokens[index + 2:end]
    return None


def _numeric_array(tokens: list[str], name: str) -> list[float]:
    values = _field_tokens(tokens, name)
    if values is None:
        return []
    result = []
    for token in values:
        try:
            result.append(float(token))
        except ValueError:
            continue
    return result


def _vector_array(tokens: list[str], name: str) -> list[tuple[float, float, float]]:
    values = _numeric_array(tokens, name)
    if len(values) % 3:
        raise ValueError(f"{name} array does not contain complete 3D vectors")
    return [
        (values[i], values[i + 1], values[i + 2])
        for i in range(0, len(values), 3)
    ]


def _scalar(tokens: list[str], name: str, default: Any) -> Any:
    for index, token in enumerate(tokens[:-1]):
        if token == name:
            value = tokens[index + 1]
            if value in {"TRUE", "FALSE"}:
                return value == "TRUE"
            try:
                number = float(value)
                return int(number) if number.is_integer() else number
            except ValueError:
                return value
    return default


def _objects_array(tokens: list[str]) -> list[HoseObject]:
    """Read Objects while preserving empty Transform entries and USE slots."""
    try:
        index = tokens.index("Objects")
    except ValueError:
        return []

    if index + 1 >= len(tokens) or tokens[index + 1] != "[":
        return []

    end = _matching(tokens, index + 1, "[", "]")
    body = tokens[index + 2:end]
    objects: list[HoseObject] = []
    cursor = 0

    while cursor < len(body):
        token = body[cursor]

        if token == "USE" and cursor + 1 < len(body):
            objects.append(HoseObject(
                kind="USE",
                reference=body[cursor + 1],
                source=f"USE {body[cursor + 1]}",
            ))
            cursor += 2
            continue

        if token == "Transform" and cursor + 1 < len(body) and body[cursor + 1] == "{":
            close = _matching(body, cursor + 1, "{", "}")
            source = " ".join(body[cursor:close + 1])
            objects.append(HoseObject(
                kind="Transform",
                source=source,
            ))
            cursor = close + 1
            continue

        # Retain other node forms as slots; the resolver can reject unsupported
        # forms explicitly instead of silently shifting point/object indices.
        if token == "DEF" and cursor + 3 < len(body):
            node_type = body[cursor + 2]
            if body[cursor + 3] == "{":
                close = _matching(body, cursor + 3, "{", "}")
                source = " ".join(body[cursor:close + 1])
                objects.append(HoseObject(
                    kind=node_type,
                    reference=body[cursor + 1],
                    source=source,
                ))
                cursor = close + 1
                continue

        if token in {"Group", "Transform", "Billboard", "Collision"} and cursor + 1 < len(body) and body[cursor + 1] == "{":
            close = _matching(body, cursor + 1, "{", "}")
            objects.append(HoseObject(
                kind=token,
                source=" ".join(body[cursor:close + 1]),
            ))
            cursor = close + 1
            continue

        cursor += 1

    return objects


def parse_hose_spline(source_text: str, component_id: str) -> HoseSpline:
    """Parse one DEF HoseSplineFlow2 node from a source-text block."""
    # HoseSplineFlow2 is inline geometry in the indexed ObjectVM block.
    marker = re.compile(r"\b(?:DEF\s+\S+\s+)?HoseSplineFlow2\b")
    match = marker.search(source_text)
    if not match:
        raise ValueError(
            f"HoseSplineFlow2 node not found in ObjectVM: {component_id}"
        )

    opening = source_text.find("{", match.end())
    if opening < 0:
        raise ValueError(f"Missing HoseSplineFlow2 block: {component_id}")

    # Brace matching is token-based so braces in comments/strings are harmless.
    tokens = _tokens(source_text[opening:])
    if not tokens or tokens[0] != "{":
        raise ValueError(f"Invalid HoseSplineFlow2 block: {component_id}")
    end = _matching(tokens, 0, "{", "}")
    node_tokens = tokens[1:end]

    hose = HoseSpline(component_id=component_id)
    hose.objects = _objects_array(node_tokens)
    hose.points = _vector_array(node_tokens, "Points")
    hose.tangents = _vector_array(node_tokens, "Tangents")

    hose.spine_curvature = float(_scalar(node_tokens, "SpineCurvature", 1.0))
    hose.points_per_segment = int(_scalar(node_tokens, "PointsPerSegment", 10))
    hose.wire_diameter = float(_scalar(node_tokens, "WireDiameter", 0.01))
    hose.cross_quality = int(_scalar(node_tokens, "cross_quality", 8))
    hose.use_intermediate_tangents = bool(
        _scalar(node_tokens, "UseIntermediateTangents", True)
    )
    hose.has_flow = bool(_scalar(node_tokens, "HasFlow", False))
    hose.flow_diameter = float(_scalar(node_tokens, "FlowDiameter", 0.0))
    hose.is_bubble = bool(_scalar(node_tokens, "IsBubble", False))
    hose.num_of_items = int(_scalar(node_tokens, "NumOfItems", 0))
    hose.flow_cycle_time = float(_scalar(node_tokens, "FlowCycleTime", 0.0))
    hose.invert_flow = bool(_scalar(node_tokens, "InvertFlow", False))
    hose.flow_transparency = float(
        _scalar(node_tokens, "FlowTransparency", 0.0)
    )

    color = _numeric_array(node_tokens, "FlowColor")
    if len(color) >= 3:
        hose.flow_color = (color[0], color[1], color[2])

    if not hose.points:
        raise ValueError(f"Hose has no control points: {component_id}")
    if len(hose.points) != len(hose.tangents):
        raise ValueError(
            f"Points/Tangents count mismatch for {component_id}: "
            f"{len(hose.points)} vs {len(hose.tangents)}"
        )
    if hose.objects and len(hose.objects) != len(hose.points):
        raise ValueError(
            f"Objects/Points count mismatch for {component_id}: "
            f"{len(hose.objects)} vs {len(hose.points)}"
        )
    if hose.points_per_segment < 1:
        raise ValueError("PointsPerSegment must be at least 1")

    return hose


def _length(vector):
    return math.sqrt(sum(value * value for value in vector))


def _normalize(vector):
    length = _length(vector)
    if length <= 1e-12:
        return (0.0, 0.0, 0.0)
    return tuple(value / length for value in vector)


def _subtract(a, b):
    return tuple(a[i] - b[i] for i in range(3))


def sample_hose_spine(
    hose: HoseSpline,
    object_frames: list[Any] | None = None,
) -> list[tuple[float, float, float]]:
    """Generate the HoseSplineFlow2 cubic-Hermite centre-line samples.

    object_frames, when supplied, contains one transform frame per Objects
    entry. Each frame must expose transform_point() and transform_vector().
    Empty Transform entries are identity frames.
    """
    points = list(hose.points)
    tangents = list(hose.tangents)

    if object_frames is not None:
        if len(object_frames) != len(points):
            raise ValueError("Object frame count does not match hose control points")
        points = [
            frame.transform_point(point)
            for frame, point in zip(object_frames, points)
        ]
        tangents = [
            frame.transform_vector(tangent)
            for frame, tangent in zip(object_frames, tangents)
        ]

    # The proprietary PROTO reverses the final tangent after object transforms.
    tangents[-1] = tuple(-value for value in tangents[-1])

    if not hose.use_intermediate_tangents and len(points) > 2:
        derived = list(tangents)
        for index in range(1, len(points) - 1):
            derived[index] = _normalize(
                _subtract(points[index + 1], points[index - 1])
            )
        tangents = derived

    samples: list[tuple[float, float, float]] = []
    for segment in range(len(points) - 1):
        p0 = points[segment]
        p1 = points[segment + 1]
        t0 = tangents[segment]
        t1 = tangents[segment + 1]
        distance = _length(_subtract(p1, p0))
        curvature = distance * hose.spine_curvature

        for step in range(hose.points_per_segment):
            t = step / hose.points_per_segment
            d = (3.0 - 2.0 * t) * t * t
            a = 1.0 - d
            b = t * (1.0 - t) ** 2 * curvature
            c = -(t * t) * (1.0 - t) * curvature

            point = tuple(
                a * p0[axis]
                + d * p1[axis]
                + b * t0[axis]
                + c * t1[axis]
                for axis in range(3)
            )
            samples.append(point)

    samples.append(points[-1])
    expected = hose.points_per_segment * (len(points) - 1) + 1
    if len(samples) != expected:
        raise AssertionError("Unexpected HoseSplineFlow2 sample count")

    return samples
