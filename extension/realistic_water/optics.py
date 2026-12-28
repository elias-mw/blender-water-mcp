"""Water optics: refraction, reflection, absorption, scattering, fine roughness. No Blender imports.

Red, green and blue are treated as the single wavelengths 650, 550 and 450 nm (simplification).

Sources
  [QF95] Quan & Fry 1995, refractive index of seawater, Applied Optics 34(18)
         (equation read in the Ocean Optics Web Book)
  [PF97] Pope & Fry 1997, absorption of pure water, Applied Optics 36
  [SB81] Smith & Baker 1981, molecular scattering, Applied Optics 20(2)
  [J68]  Jerlov 1968, exponential absorption by dissolved matter (read in the Ocean Optics Web Book)
  [L02]  Lee, Carder & Arnone 2002 (QAA): particle power law and the 0.52 / 1.7 surface factors,
         read second-hand in the QAA v5 update and in Xue et al. 2019
  [G88]  Gordon et al. 1988: r_rs = g0 u + g1 u^2; g0 = 0.084, g1 = 0.17 as quoted in Xue et al. 2019
  [M94]  Maritorena, Morel & Gentili 1994, shallow water, Limnol. Oceanogr. 39(7), eq. 9a
  [CM54] Cox & Munk 1954, slopes of the sea surface, J. Opt. Soc. Am. 44(11)
"""
import math

RGB_NM = (650.0, 550.0, 450.0)
PURE_ABSORPTION = (0.340, 0.0565, 0.00922)      # 1/m [PF97]
PURE_SCATTERING = (0.00096, 0.00194, 0.00454)   # 1/m [SB81]
DISSOLVED_SLOPE = 0.014                         # 1/nm, usual visible value for [J68]
G0, G1 = 0.084, 0.17                            # [G88]


def refractive_index(temperature, salinity, nm=589.0):
    """[QF95]. temperature in deg C (1 to 30), salinity in parts per thousand (0 to 35)."""
    t, s = temperature, salinity
    return (1.31405 + (1.779e-4 - 1.05e-6 * t + 1.6e-8 * t * t) * s - 2.02e-6 * t * t
            + (15.868 + 0.01155 * s - 0.00423 * t) / nm - 4382 / nm ** 2 + 1.1455e6 / nm ** 3)


def reflectance(cos_incidence, n):
    """Fresnel reflection of unpolarised light, from air. Blender's Fresnel node uses the same equations."""
    c = cos_incidence
    g = math.sqrt(n * n - 1 + c * c)
    return 0.5 * ((g - c) / (g + c)) ** 2 * (1 + ((c * (g + c) - 1) / (c * (g - c) + 1)) ** 2)


def coefficients(dissolved, turbidity, particle_slope, absorption_scale=1.0):
    """(absorption, backscatter) in 1/m for red, green, blue.

    dissolved: absorption by dissolved matter at 440 nm; a = a(440) exp(-0.014 (nm - 440))   [J68]
    turbidity: backscatter of particles at 550 nm; b = b(550) (550 / nm)^slope               [L02]
    Pure water adds [PF97] and half of [SB81], since molecules scatter equally forwards and back.
    absorption_scale is ARTISTIC; 1 is physical.
    """
    absorb = [absorption_scale * (a + dissolved * math.exp(-DISSOLVED_SLOPE * (nm - 440)))
              for a, nm in zip(PURE_ABSORPTION, RGB_NM)]
    back = [b / 2 + turbidity * (550 / nm) ** particle_slope for b, nm in zip(PURE_SCATTERING, RGB_NM)]
    return absorb, back


def attenuation(absorb, back):
    """K = a + b_b in 1/m. Forward scattering is taken to keep light on its way (simplification)."""
    return [a + b for a, b in zip(absorb, back)]


def deep_colour(absorb, back):
    """Reflectance of bottomless water seen from above, as a diffuse colour for red, green, blue.

    u = b_b / (a + b_b), r = g0 u + g1 u^2 [G88]; above the surface R = 0.52 r / (1 - 1.7 r) [L02].
    R is per steradian, so a diffuse surface of the same brightness has the colour pi R.
    """
    result = []
    for a, b in zip(absorb, back):
        u = b / (a + b)
        r = G0 * u + G1 * u * u
        result.append(math.pi * 0.52 * r / (1 - 1.7 * r))
    return result


def slope_variance(wind_speed):
    """Mean square slope of the sea in every direction together: 0.003 + 0.00512 U [CM54], clean surface.

    Measured from 1 to 14 m/s; stronger wind extrapolates. No wind means a mirror (made here).
    """
    return 0.003 + 0.00512 * wind_speed if wind_speed > 0 else 0.0
