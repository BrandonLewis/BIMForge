"""Wall bars against a pipe opening (D89, D90): a straight bar run in a wall
face that meets an opening stops at the opening less cover, and the pieces
either side are bars of their own (every piece kept, however short).

Faces are (u, z): u along the wall, z up from the top of footing. An
`Opening` is the pipe as the wall cuts it: an ellipse of semi-axes `a`
along u and `b` up about (cu, cz) (a circle when a == b; a skewed pipe
widens a), or, with `flat_invert`, D89's CMP arch, the ellipse's upper half
on a flat invert at cz. `grow` widens it by the cover the bars keep: the
ellipse's semi-axes each grow by it (exact for a circle; an ellipse's true
offset is not an ellipse, and this differs from it by a hair at the flanks),
the arch's invert drops by it.

The lap a closed bar takes (a hoop round the opening) is ACI 318's
simplified development length (Table 25.4.2.3, as the user chose for
D90's hoops), Class B: 1.3 x fy / (25 sqrt(f'c)) db for #6 and smaller,
fy / (20 sqrt(f'c)) db above, every factor 1.0.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from bimforge.author.primitives import BAR_PROPS

_EPS = 1e-9


@dataclass(frozen=True)
class Opening:
    cu: float
    cz: float
    a: float
    b: float
    flat_invert: bool = False

    @classmethod
    def of_ring(cls, ring) -> "Opening":
        """The opening a void ring that remembers its curve draws
        (CircleRing.circle: (cu, cz, r) or (cu, cz, a, r))."""
        c = ring.circle
        return cls(c[0], c[1], c[2], c[2]) if len(c) == 3 else \
            cls(c[0], c[1], c[2], c[3])

    def z_span(self, u: float, grow: float = 0.0):
        """(z_lo, z_hi) the grown opening fills on the vertical at u, or
        None where it misses it."""
        a, b = self.a + grow, self.b + grow
        t = (u - self.cu) / a
        if abs(t) >= 1.0:
            return None
        h = b * math.sqrt(1.0 - t * t)
        if self.flat_invert:
            return (self.cz - grow, self.cz + h)
        return (self.cz - h, self.cz + h)

    def u_span(self, z: float, grow: float = 0.0):
        """(u_lo, u_hi) the grown opening fills on the horizontal at z, or
        None where it misses it."""
        a, b = self.a + grow, self.b + grow
        if self.flat_invert:
            if z < self.cz - grow:
                return None
            t = max(z - self.cz, 0.0) / b
        else:
            t = (z - self.cz) / b
        if abs(t) >= 1.0:
            return None
        w = a * math.sqrt(1.0 - t * t)
        return (self.cu - w, self.cu + w)


def cut_run(lo: float, hi: float, spans) -> list:
    """The pieces of the run lo..hi left when every span (lo, hi), or None,
    is taken out of it, in order; a piece of no length is no piece."""
    pieces = [(lo, hi)]
    for s in spans:
        if s is None:
            continue
        s_lo, s_hi = s
        out = []
        for p_lo, p_hi in pieces:
            if s_hi <= p_lo or s_lo >= p_hi:
                out.append((p_lo, p_hi))
                continue
            if s_lo > p_lo:
                out.append((p_lo, s_lo))
            if s_hi < p_hi:
                out.append((s_hi, p_hi))
        pieces = out
    return [(p, q) for p, q in pieces if q - p > _EPS]


def class_b_lap_ft(size: int, fy_psi: float, fc_psi: float) -> float:
    """ACI 318's simplified Class B tension lap, ft: 1.3 l_d, l_d =
    fy / (25 sqrt(f'c)) db for #6 and smaller, fy / (20 sqrt(f'c)) db for
    #7 and larger, every modification factor 1.0."""
    db_in = BAR_PROPS[size][0]
    ld_in = fy_psi / ((25.0 if size <= 6 else 20.0) * math.sqrt(fc_psi)) * db_in
    return 1.3 * ld_in / 12.0


def ellipse_perimeter(a: float, b: float) -> float:
    """Ramanujan's second approximation (exact for a circle)."""
    h = ((a - b) / (a + b)) ** 2
    return math.pi * (a + b) * (1.0 + 3.0 * h / (10.0 + math.sqrt(4.0 - 3.0 * h)))
