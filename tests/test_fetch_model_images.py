import unittest

from src.fetch_model_images import article_title, file_details, https_url, slug


def page(license_name, **meta):
    fields = {"LicenseShortName": license_name, "Artist": '<a href="//x">Ana &amp; Ion</a>', **meta}
    return {"imageinfo": [{"url": "https://u/full.jpg", "thumburl": "https://u/960.jpg",
                           "descriptionurl": "https://commons.wikimedia.org/wiki/File:A.jpg",
                           "extmetadata": {key: {"value": value} for key, value in fields.items()}}]}


class FetchModelImagesTests(unittest.TestCase):
    def test_titles_follow_wikipedia_names(self):
        self.assertEqual(article_title("BMW", "Seria 3"), "BMW 3 Series")
        self.assertEqual(article_title("Mercedes-Benz", "C"), "Mercedes-Benz C-Class")
        self.assertEqual(article_title("Mercedes-Benz", "GLE"), "Mercedes-Benz GLE")
        self.assertEqual(article_title("Land Rover", "Range Rover Sport"), "Range Rover Sport")
        self.assertEqual(article_title("Skoda", "Octavia"), "Škoda Octavia")

    def test_slug_is_a_plain_file_name(self):
        self.assertEqual(slug("Citroën", "C5 Aircross"), "citroen-c5-aircross")
        self.assertEqual(slug("X", "../a"), "x-a")

    def test_only_free_licenses_are_accepted(self):
        for name in ("CC BY-SA 4.0", "CC BY 3.0", "CC0", "Public domain"):
            self.assertIsNotNone(file_details(page(name)), name)
        for name in ("CC BY-NC 4.0", "CC BY-ND 2.0", "CC BY-NC-SA 4.0", "Fair use", ""):
            self.assertIsNone(file_details(page(name)), name)
        self.assertIsNone(file_details({}))

    def test_author_is_plain_text_and_links_are_https(self):
        self.assertEqual(file_details(page("CC0"))["author"], "Ana & Ion")
        self.assertEqual(https_url("http://creativecommons.org/x"), "https://creativecommons.org/x")
        self.assertEqual(https_url("javascript:alert(1)"), "")


if __name__ == "__main__":
    unittest.main()
