import unittest

import notes


class NotesTest(unittest.TestCase):
    def test_add_and_search(self):
        store = []
        notes.add(store, 'Groceries', 'milk and eggs')
        notes.add(store, 'Work', 'ship the release')
        self.assertEqual([n['title'] for n in notes.search(store, 'MILK')], ['Groceries'])

    def test_a_title_is_required(self):
        with self.assertRaises(ValueError):
            notes.add([], '   ')

    def test_a_long_title_is_refused(self):
        with self.assertRaises(ValueError):
            notes.add([], 'x' * 81)


if __name__ == '__main__':
    unittest.main()
