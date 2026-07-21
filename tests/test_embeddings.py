import unittest

from app.embeddings import DemoEmbeddingProvider


def cosine_similarity(left, right):
    return sum(a * b for a, b in zip(left, right))


class DemoEmbeddingProviderTests(unittest.TestCase):
    def setUp(self):
        self.provider = DemoEmbeddingProvider()

    def test_returns_declared_dimension(self):
        self.assertEqual(len(self.provider.embed("reset password")), 3)

    def test_vectors_are_normalized(self):
        vector = self.provider.embed("vpn connection")
        magnitude = sum(value * value for value in vector) ** 0.5
        self.assertAlmostEqual(magnitude, 1.0)

    def test_related_demo_terms_are_closer(self):
        query = self.provider.embed("reset my password")
        password = self.provider.embed("account credential recovery")
        expense = self.provider.embed("travel receipt reimbursement")
        self.assertGreater(
            cosine_similarity(query, password), cosine_similarity(query, expense)
        )


if __name__ == "__main__":
    unittest.main()
