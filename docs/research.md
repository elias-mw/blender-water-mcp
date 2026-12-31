# Research

This page lists the publications behind the plugin and what each one is used for. The source files name them again beside each formula.

The papers were consulted for the formulas and constants listed here, not read from end to end. *Second-hand* means that a formula or constant was taken from another source that quotes it.

## Wind waves

- Hasselmann, K. et al. (1973). *Measurements of wind-wave growth and swell decay during the Joint North Sea Wave Project (JONSWAP)*. Deutsche Hydrographische Zeitschrift, Supplement A8(12). [PDF](https://pure.mpg.de/rest/items/item_3262854/component/file_3282032/content). Spectrum and growth with fetch.
- Pierson, W. J., Moskowitz, L. (1964). *A proposed spectral form for fully developed wind seas*. Journal of Geophysical Research 69(24), 5181 ff. [PDF](https://data-ww3.ifremer.fr/COURS/OLD_COURSES/LECTURES/Pierson_Moskowitz_JGR1964.pdf). Fully developed sea.
- Bouws, E., Günther, H., Rosenthal, W., Vincent, C. L. (1985). *Similarity of the wind wave spectrum in finite depth water: 1. Spectral form*. Journal of Geophysical Research 90(C1), 975–986. [PDF](https://pure.mpg.de/rest/items/item_2514801_2/component/file_3514893/content). Depth factor; closed form second-hand from the [wavespectra documentation](https://wavespectra.readthedocs.io/en/latest/construction.html).
- Hasselmann, D. E., Dunckel, M., Ewing, J. A. (1980). *Directional wave spectra observed during JONSWAP 1973*. Journal of Physical Oceanography 10, 1264–1280. [Page](https://journals.ametsoc.org/view/journals/phoc/10/8/1520-0485_1980_010_1264_dwsodj_2_0_co_2.xml). Direction spread; constants second-hand from [godot-ocean-waves](https://github.com/Chris-Baker/godot-ocean-waves).
- Tessendorf, J. (2004). *Simulating Ocean Water*. SIGGRAPH course notes. [PDF](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2004.pdf). Surface from wave components, choppiness, looping.

## Ripples and wakes

- Tessendorf, J. (2014). *eWave: Using an Exponential Solver on the iWave Problem*. Technical note. [PDF](https://jtessen.people.clemson.edu/reports/papers_files/ewavealgorithm.pdf). Ripple solver.
- Tessendorf, J. (2017). *Gilligan: A Prototype Framework for Simulating and Rendering Maritime Environments*. Technical document. [PDF](https://jtessen.people.clemson.edu/reports/papers_files/simdoc.pdf). Time step, and wave speed with depth and surface tension.
- Jeschke, S., Wojtan, C. (2017). *Water Wave Packets*. [PDF](https://research-explorer.ista.ac.at/download/470/7359/wavepackets_final.pdf). Fading by viscosity.
- Closa, F., Chepelianskii, A. D., Raphaël, E. (2010). [PDF](https://elieraphael.github.io/Publications/CapillarySudden.pdf). Surface tension and density of water.
- Rabaud, M., Moisy, F. (2013). *Ship wakes: Kelvin or Mach angle?* Physical Review Letters 110, 214503. [arXiv](https://arxiv.org/abs/1304.2653). Wake angle, for the checks.
- Darmon, A., Benzaquen, M., Raphaël, E. (2014). *Kelvin wake pattern at large Froude numbers*. Journal of Fluid Mechanics 738, R3. [arXiv](https://arxiv.org/html/1309.6751v2). Wake angle, for the checks.

## Pouring, splashing and the join

- Ferstl, F., Ando, R., Wojtan, C., Westermann, R., Thuerey, N. (2016). *Narrow Band FLIP for Liquid Simulations*. Computer Graphics Forum 35(2). [Page](https://www.cs.cit.tum.de/cg/research/publications/2016/narrow-band-flip-for-liquid-simulations/). The method of Blender's solver.
- Jiang, C. et al. (2015). *The Affine Particle-In-Cell Method*. ACM Transactions on Graphics 34(4), 51. [DOI](https://doi.org/10.1145/2766996). The optional solver method.
- Ihmsen, M., Akinci, N., Akinci, G., Teschner, M. (2012). *Unified spray, foam and air bubbles for particle-based fluids*. The Visual Computer 28, 669–677. [DOI](https://doi.org/10.1007/s00371-012-0697-9). Spray, foam and bubbles.
- MIT OpenCourseWare 18.357, *Fluid Jets*, eq. 11.10. [PDF](https://ocw.mit.edu/courses/18-357-interfacial-phenomena-fall-2010/d77da8d5f1bb8b69a62682bc0dbc5845_MIT18_357F10_Lecture11.pdf). Speed and shape of a falling stream.
- Lherm, V., Deguen, R. (2023). *Velocity field and cavity dynamics in drop impact experiments*. Journal of Fluid Mechanics 962, A21. [DOI](https://doi.org/10.1017/jfm.2023.297). Crater size and time, for the checks.
- Wang, S. et al. (2026). *Hamiltonian Two-Way Coupling of Nonlinear Waves and 3D Flows*. ACM Transactions on Graphics, to appear. [arXiv](https://arxiv.org/abs/2608.25203). Join between liquid and waves, eqs. 33–34.
- Stomakhin, A., Selle, A. (2017). *Fluxed Animated Boundary Method*. ACM Transactions on Graphics 36(4), 68. [DOI](https://doi.org/10.1145/3072959.3073597). Considered for the join; Blender's solver does not offer it.

## Colour, light and foam

- Pope, R. M., Fry, E. S. (1997). *Absorption spectrum (380–700 nm) of pure water. II*. Applied Optics 36, 8710–8723. [Data](https://omlc.org/spectra/water/data/pope97.txt). Absorption.
- Smith, R. C., Baker, K. S. (1981). *Optical properties of the clearest natural waters (200–800 nm)*. Applied Optics 20(2), 177–184. [PDF](http://hep.ucsb.edu/people/hnn/n/smithbakerwaterattenuation.pdf). Scattering by water molecules.
- Quan, X., Fry, E. S. (1995). *Empirical equation for the index of refraction of seawater*. Applied Optics 34(18), 3477–3480. [DOI](https://doi.org/10.1364/AO.34.003477). Second-hand from the [Ocean Optics Web Book](https://www.oceanopticsbook.info/view/optical-constituents-of-the-ocean/water).
- Jerlov, N. G. (1968). *Optical Oceanography*. Elsevier. Dissolved matter; second-hand from the Ocean Optics Web Book. No free copy was found.
- Lee, Z., Carder, K. L., Arnone, R. A. (2002). *Deriving inherent optical properties from water color*. Applied Optics 41(27), 5755–5772. [DOI](https://doi.org/10.1364/AO.41.005755). Particles; second-hand.
- Gordon, H. R. et al. (1988). *A semianalytic radiance model of ocean color*. Journal of Geophysical Research 93(D9), 10909–10924. [DOI](https://doi.org/10.1029/JD093iD09p10909). Colour of deep water; second-hand.
- Maritorena, S., Morel, A., Gentili, B. (1994). *Diffuse reflectance of oceanic shallow waters: Influence of water depth and bottom albedo*. Limnology and Oceanography 39(7), 1689–1703. [DOI](https://doi.org/10.4319/lo.1994.39.7.1689). Shallow water, eq. 9a.
- Cox, C., Munk, W. (1954). *Measurement of the roughness of the sea surface from photographs of the sun's glitter*. Journal of the Optical Society of America 44(11), 838–850. [DOI](https://doi.org/10.1364/JOSA.44.000838). Fine roughness.
- Callaghan, A. et al. (2008). *Relationship of oceanic whitecap coverage to wind speed and wind history*. Geophysical Research Letters 35(23). [Paper](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2008GL036165). Foam cover; second-hand from [Salisbury et al. 2013](https://eprints.whiterose.ac.uk/id/eprint/77830/1/Salisbury_2013_JGR_jgrc20436.pdf).
- Callaghan, A. H. (2013). *An improved whitecap timescale for sea spray aerosol production flux modeling using the discrete whitecap method*. Journal of Geophysical Research: Atmospheres 118, 9997–10010. [Paper](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1002/jgrd.50768). How long foam lasts.
- Tessendorf, J., Reinhardt, C., Gao, L. (2023). *Whitecap Phenomenology for Ocean Surface Simulation*. Technical report, Clemson University. [PDF](https://jtessen.people.clemson.edu/reports/papers_files/whitecap_fraction.pdf). Where foam appears.
- Cummings, P. D., Chanson, H. (1999). *An experimental study of individual air bubble entrainment at a planar plunging jet*. Trans IChemE 77, Part A. [PDF](https://staff.civil.uq.edu.au/h.chanson/reprints/ichem99.pdf). Landing speed above which a stream carries air into a pool, eq. 1.
- Ervine, D. A., Falvey, H. T. (1987). *Behaviour of turbulent water jets in the atmosphere and in plunge pools*. Speed above which falling water takes in air; second-hand from [Withers 1991](https://theses.gla.ac.uk/8246/), PhD thesis, University of Glasgow.
- Koepke, P. (1984). *Effective reflectance of oceanic whitecaps*. Applied Optics 23(11), 1816 ff. [PDF](https://user.eumetsat.int/s3/eup-strapi-media/pdf_il_07_07_13_a_dfa14e9e2f.pdf). Brightness of fresh foam.

