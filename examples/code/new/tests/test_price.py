import unittest
from price import total


class Existing(unittest.TestCase):
    def test_sum(self):
        self.assertEqual(total([10, 20]), 30)

    def test_discount(self):
        self.assertEqual(total([10, 20], 5), 25)


class Bug(unittest.TestCase):
    def test_never_negative(self):
        self.assertEqual(total([10], 50), 0)
