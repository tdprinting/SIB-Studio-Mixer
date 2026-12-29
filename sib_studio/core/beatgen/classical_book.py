"""Single lines read from historical scores. See docs/CLASSICAL_BOOK.md.

Each note gives a start and gate in sixteenth steps, MIDI pitch and velocity.
Backing degrees, dynamics and suggested beat tempos are arrangement choices.
"""


def _elise():
    # Count the pickup as the first two of 48 printed sixteenths. Map each
    # endpoint separately so neighbouring triplets share an exact boundary.
    line = (
        (0, 1, 76, 70), (1, 1, 75, 55),
        (2, 1, 76, 75), (3, 1, 75, 60), (4, 1, 76, 78),
        (5, 1, 71, 61), (6, 1, 74, 69), (7, 1, 72, 63),
        (8, 2, 69, 74), (11, 1, 60, 51), (12, 1, 64, 56), (13, 1, 69, 64),
        (14, 2, 71, 71), (17, 1, 64, 53), (18, 1, 68, 60), (19, 1, 71, 66),
        (20, 2, 72, 77), (23, 1, 64, 54), (24, 1, 76, 73), (25, 1, 75, 59),

        (26, 1, 76, 79), (27, 1, 75, 63), (28, 1, 76, 81),
        (29, 1, 71, 64), (30, 1, 74, 73), (31, 1, 72, 66),
        (32, 2, 69, 76), (35, 1, 60, 52), (36, 1, 64, 58), (37, 1, 69, 62),
        (38, 2, 71, 70), (41, 1, 64, 51), (42, 1, 72, 66), (43, 1, 71, 57),
        (44, 4, 69, 69),
    )
    return tuple((4 * t / 3, 4 * (t + d) / 3 - 4 * t / 3, pitch, velocity)
                 for t, d, pitch, velocity in line)


THEMES = (
    {
        "id": "elise",
        "title": "Für Elise, WoO 59",
        "composer": "Ludwig van Beethoven",
        "published": 1867,
        "edition": "J. G. Cotta, ed. Ludwig Nohl, No. 33, p. 28, pickup and bars 1–8",
        "url": ("https://upload.wikimedia.org/wikipedia/commons/7/7c/"
                "IMSLP103834-PMLP14377-F%C3%BCr_Elise,_Beethoven-WoO.059,_1867.pdf#page=1"),
        "category": "Classical",
        "key": 9,
        "scale": "minor",
        "bpm": 112,
        "degrees": (0, 4, 0, 0),
        "notes": _elise(),
    },
    {
        "id": "nachtmusik",
        "title": "Eine kleine Nachtmusik, K. 525",
        "composer": "Wolfgang Amadeus Mozart",
        "published": 1900,  # Catalogue estimate for the undated Peters plate.
        "edition": "C. F. Peters 8898, arr. Otto Singer, c. 1900, I. Allegro, p. 3, bars 1–4",
        "url": ("https://upload.wikimedia.org/wikipedia/commons/3/36/"
                "Eine_kleine_Nachtmusik,_K.525_(IA_imslp-kleine-nachtmusik-k525-mozart-wolfgang-amadeus).pdf#page=3"),
        "category": "Classical",
        "key": 7,
        "scale": "major",
        "bpm": 128,
        "degrees": (0, 0, 4, 4),
        "notes": (
            (0, 4, 79, 98), (6, 2, 74, 71), (8, 4, 79, 94), (14, 2, 74, 74),
            (16, 2, 79, 88), (18, 2, 74, 72), (20, 2, 79, 83), (22, 2, 83, 90),
            (24, 4, 86, 101),

            (32, 4, 84, 95), (38, 2, 81, 70), (40, 4, 84, 91), (46, 2, 81, 73),
            (48, 2, 84, 89), (50, 2, 81, 81), (52, 2, 78, 76), (54, 2, 81, 84),
            (56, 4, 74, 92),
        ),
    },
    {
        "id": "mountain_king",
        "title": "In the Hall of the Mountain King",
        "composer": "Edvard Grieg",
        "published": 1899,
        "edition": "G. Schirmer 14653, ed. Louis Oesterle, Op. 46, IV, p. 15, bars 30–33",
        "url": ("https://urresearch.rochester.edu/fileDownloadForInstitutionalItem.action"
                "?itemFileId=54277&itemId=17387#page=19"),
        "category": "Classical",
        "key": 11,
        "scale": "minor",
        "bpm": 138,
        "degrees": (0, 4, 5, 0),
        "notes": (
            # Primo, fourth system. Short releases for the dots, then a tenuto.
            (0, 1.2, 71, 80), (2, 1, 73, 62), (4, 1.1, 74, 70), (6, 1, 76, 67),
            (8, 1.2, 78, 82), (10, 1, 74, 65), (12, 2.2, 78, 76),

            (16, 1.2, 77, 81), (18, 1, 73, 64), (20, 2, 77, 75),
            (24, 1.2, 76, 80), (26, 1, 72, 63), (28, 2, 76, 73),

            (32, 1.1, 69, 72), (34, 1, 70, 61), (36, 1.1, 71, 69), (38, 1, 73, 65),
            (40, 1.2, 74, 75), (42, 1, 71, 66), (44, 1.1, 74, 78), (46, 1.2, 79, 87),

            (48, 1.2, 78, 82), (50, 1, 74, 68), (52, 1.1, 71, 64), (54, 1, 74, 73),
            (56, 8, 78, 86),
        ),
    },
)
