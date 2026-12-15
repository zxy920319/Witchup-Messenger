from deploy.backup import backup
from examples.cutover import Attempt, reconcile
from test.test_store import Fixture


class Cutover(Fixture):
    def test_partial_and_unknown(self):
        plan = reconcile(
            [("today", "mirror"), ("today", "phone"), ("next", "phone")],
            [
                Attempt("today", "mirror", "accepted"),
                Attempt("today", "phone", "uncertain"),
                Attempt("next", "phone", "failed"),
            ],
        )
        self.assertEqual(plan["resume"], {("next", "phone")})
        self.assertEqual(plan["hold"], {("today", "phone")})
        self.assertEqual(plan["sent"], {("today", "mirror")})

    def test_snapshot_without_worker(self):
        self.submit()
        self.store.claim("mobile")
        backup(self.root / "test.sqlite", self.root / "copy")
        with self.assertRaises(FileExistsError):
            backup(self.root / "test.sqlite", self.root / "copy")
        self.assertEqual(self.store.metrics()["sending"], 1)
        self.assertEqual(self.open("copy").metrics()["uncertain"], 1)
