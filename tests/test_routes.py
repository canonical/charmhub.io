import unittest
from webapp.app import app


class TestRoutes(unittest.TestCase):
    def setUp(self):
        """
        Set up Flask app for testing
        """
        app.testing = True
        self.client = app.test_client()

    def test_homepage(self):
        """
        When given the index URL,
        we should return a 200 status code
        """

        self.assertEqual(self.client.get("/").status_code, 200)

    def test_pragma_icon(self):
        with self.client.get("/icons/close.svg") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/svg+xml")
            self.assertIn(b'id="close"', response.data)

    def test_missing_pragma_icon(self):
        self.assertEqual(
            self.client.get("/icons/not-a-pragma-icon.svg").status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
