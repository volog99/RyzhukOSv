import unittest

from agenthub import surfaces


class TestSurfaces(unittest.TestCase):
    def test_nine_sections(self):
        self.assertEqual(len(surfaces.sections()), 9)

    def test_forty_one_surfaces(self):
        self.assertEqual(len(surfaces.surfaces()), 41)

    def test_every_surface_id_is_unique(self):
        ids = [s["id"] for s in surfaces.surfaces()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_surface_belongs_to_a_known_section(self):
        known = {s["id"] for s in surfaces.sections()}
        for surface in surfaces.surfaces():
            self.assertIn(surface["section"], known)

    def test_the_owner_sees_everything(self):
        self.assertEqual(len(surfaces.surfaces_for("owner")), 41)

    def test_a_staff_member_does_not_see_owner_only_pages(self):
        visible = surfaces.surfaces_for("staff")
        ids = [s["id"] for s in visible]
        self.assertNotIn("impost/utenti", ids)
        self.assertEqual(len(visible), 40)
