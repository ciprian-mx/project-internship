"""A temporary data folder with an invented student, for the tests."""
import shutil
import tempfile
import unittest
from unittest import mock

from app.store import Store

PROFILE = {
    "person": {"first_name": "Nora-Lin", "last_name": "Sample", "email": "nora@example.com", "phone": "+34 600 000 000", "country": "Spain", "citizenship": ["Spain"]},
    "studies": {"university": "Example University", "degree": "Bachelor of Computer Science", "level": "bachelor", "year": 3, "years": 4, "graduation": "2028-07"},
    "available": {"from": "2027-07-05", "to": "2027-10-03"}, "languages": ["Spanish", "English"],
    "search": {"season": 2027, "regions": {"Switzerland": 3, "EU": 3, "UK": 2, "Remote": 2, "US": 1}, "roles": {"ml": 3, "software": 2, "research": 2, "data": 1}},
}


class WithStore(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="internship-test-")
        self.addCleanup(shutil.rmtree, self.root, True)
        patch = mock.patch("os.fsync")  # a test need not wait for the disk
        patch.start()
        self.addCleanup(patch.stop)
        self.store = Store(self.root)
        self.store.create(PROFILE)
