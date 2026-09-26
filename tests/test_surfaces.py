import unittest

from ryzhuk_os import surfaces


class TestSurfaces(unittest.TestCase):
    def test_nine_sections(self):
        self.assertEqual(len(surfaces.sections()), 9)

    def test_forty_eight_surfaces(self):
        self.assertEqual(len(surfaces.surfaces()), 48)

    def test_every_surface_id_is_unique(self):
        ids = [s["id"] for s in surfaces.surfaces()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_surface_belongs_to_a_known_section(self):
        known = {s["id"] for s in surfaces.sections()}
        for surface in surfaces.surfaces():
            self.assertIn(surface["section"], known)

    def test_the_owner_sees_everything(self):
        self.assertEqual(len(surfaces.surfaces_for("owner")), 48)

    def test_a_staff_member_does_not_see_owner_only_pages(self):
        visible = surfaces.surfaces_for("staff")
        ids = [s["id"] for s in visible]
        self.assertNotIn("impost/utenti", ids)
        self.assertNotIn("org/cognitive", ids)
        self.assertNotIn("org/datacenter", ids)
        self.assertEqual(len(visible), 45)

    def test_the_pages_that_precede_the_registry_are_registered(self):
        """Le pagine del guscio non possono vivere fuori dal registro.

        `org/selfmgmt`, `org/cognitive` e `org/datacenter` esistevano solo in
        `index.html`: raggiungibili dal menu ma invisibili a `/api/surfaces`,
        quindi fuori dal filtro per ruolo. Il registro e' l'unica fonte, e
        queste tre devono starci.
        """
        ids = {s["id"] for s in surfaces.surfaces()}
        for expected in ("org/selfmgmt", "org/cognitive", "org/datacenter"):
            with self.subTest(surface=expected):
                self.assertIn(expected, ids)

    def test_owner_only_covers_the_operational_surfaces(self):
        owner_only = {s["id"] for s in surfaces.surfaces() if s["ownerOnly"]}
        self.assertEqual(owner_only, {"impost/utenti", "org/cognitive", "org/datacenter"})
