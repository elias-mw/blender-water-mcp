"""When does moving water take in air? Only then may it carry foam. NumPy only.

Foam is a raft of bubbles floating on water. A falling stream has no surface on which bubbles could gather, so it is
clear unless it is fast and turbulent enough to tear its own skin. Air normally enters where the stream lands.

  landing    a stream carries air into a pool above V = (sigma / mu) 0.0109 (1 + 3.375 exp(-80 Tu)) [CC99]:
             3.5 m/s for smooth streams down to 0.8 m/s for rough ones
  falling    the skin of a stream tears where its turbulent speed Tu V exceeds (8 sigma g / rho)^(1/4) = 0.275 m/s [EF87]
  Tu         turbulent speed over mean speed. About 0.04 in the middle of a long pipe

Above the limit the effect grows to full strength at 1.5 times the limit. ARTISTIC: the papers give the limit only.

Sources
  [CC99]  Cummings & Chanson 1999, individual air bubble entrainment at a planar plunging jet, eq. 1.
          https://staff.civil.uq.edu.au/h.chanson/reprints/ichem99.pdf
  [EF87]  Ervine & Falvey 1987, Behaviour of turbulent water jets in the atmosphere and in plunge pools. Read
          second-hand in Withers 1991, thesis, University of Glasgow, eqs. 2.89 to 2.93
"""
import math

import numpy as np

FULL = 0.5             # share above the limit at which the effect is complete. ARTISTIC


def landing_limit(turbulence, tension, density, viscosity):
    """Speed (m/s) above which a stream carries air into the pool it falls into. [CC99]; viscosity in m2/s."""
    return tension / max(density * viscosity, 1e-12) * 0.0109 * (1 + 3.375 * math.exp(-80 * turbulence))


def falling_limit(turbulence, tension, density, gravity):
    """Speed (m/s) above which the skin of falling water tears and takes in air. [EF87]"""
    return (8 * tension * gravity / density) ** 0.25 / max(turbulence, 1e-6)


def share(speed, limit):
    """0 up to the limit, 1 from (1 + FULL) times the limit."""
    x = np.clip((np.asarray(speed, float) / max(limit, 1e-9) - 1) / FULL, 0, 1)
    return x * x * (3 - 2 * x)
