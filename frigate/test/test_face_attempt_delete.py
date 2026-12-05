"""Verify that deleting a recognition image removes only selected training data."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from frigate.embeddings import EmbeddingsContext


class TestDeleteFaceAttempt(unittest.TestCase):
    """Use isolated files to verify exact matching and deletion behavior."""

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("frigate.embeddings.FACE_DIR", str(self.root)))
        self.context = EmbeddingsContext.__new__(EmbeddingsContext)
        self.clear = self.enterContext(
            patch.object(self.context, "clear_face_classifier")
        )
        self.attempt = self.image("train", "attempt.webp", b"reference")

    def image(self, collection: str, filename: str, data: bytes) -> Path:
        """Write a fixture image under the temporary face directory."""
        folder = self.root / collection
        folder.mkdir(exist_ok=True)
        path = folder / filename
        path.write_bytes(data)
        return path

    def test_removes_renamed_exact_copy_only_in_selected_collection(self) -> None:
        copy = self.image("alice", "alice-1.webp", b"reference")
        different = self.image("alice", "alice-2.webp", b"different")
        other_collection = self.image("bob", "bob-1.webp", b"reference")
        other_attempt = self.image("train", "other.webp", b"reference")

        deleted = self.context.delete_face_attempt(
            self.attempt.name, matching_collection="alice"
        )

        self.assertEqual(deleted, 1)
        self.assertFalse(self.attempt.exists())
        self.assertFalse(copy.exists())
        self.assertTrue(different.exists())
        self.assertTrue(other_collection.exists())
        self.assertTrue(other_attempt.exists())
        self.clear.assert_called_once()

    def test_removes_explicitly_selected_training_image(self) -> None:
        edited = self.image("alice", "alice-1.webp", b"edited")
        other = self.image("alice", "alice-2.webp", b"different")

        deleted = self.context.delete_face_attempt(
            self.attempt.name,
            matching_collection="alice",
            selected_image=("alice", edited.name),
        )

        self.assertEqual(deleted, 1)
        self.assertFalse(edited.exists())
        self.assertFalse(self.attempt.exists())
        self.assertTrue(other.exists())
        self.clear.assert_called_once()

    def test_does_not_remove_other_training_images_when_no_copy_matches(self) -> None:
        different = self.image("alice", "alice-1.webp", b"different")

        self.assertEqual(
            self.context.delete_face_attempt(
                self.attempt.name, matching_collection="alice"
            ),
            0,
        )

        self.assertFalse(self.attempt.exists())
        self.assertTrue(different.exists())
        self.clear.assert_not_called()

    def test_repeated_deletion_is_safe_after_collection_is_empty(self) -> None:
        copy = self.image("alice", "alice-1.webp", b"reference")
        options = {
            "matching_collection": "alice",
            "selected_image": ("alice", copy.name),
        }

        self.assertEqual(
            self.context.delete_face_attempt(self.attempt.name, **options), 1
        )
        self.assertEqual(
            self.context.delete_face_attempt(self.attempt.name, **options), 0
        )
        self.assertTrue(self.attempt.parent.is_dir())
        self.assertFalse(copy.parent.exists())
        self.clear.assert_called_once()

    def test_invalid_selection_leaves_the_attempt_and_collection_intact(self) -> None:
        copy = self.image("alice", "alice-1.webp", b"reference")

        with self.assertRaises(ValueError):
            self.context.delete_face_attempt(
                self.attempt.name,
                matching_collection="alice",
                selected_image=("train", self.attempt.name),
            )

        self.assertTrue(self.attempt.exists())
        self.assertTrue(copy.exists())
        self.clear.assert_not_called()

    def test_failed_training_removal_leaves_attempt_available_for_retry(self) -> None:
        copy = self.image("alice", "alice-1.webp", b"reference")
        with (
            patch.object(Path, "unlink", side_effect=PermissionError),
            self.assertRaises(PermissionError),
        ):
            self.context.delete_face_attempt(
                self.attempt.name, matching_collection="alice"
            )

        self.assertTrue(self.attempt.exists())
        self.assertTrue(copy.exists())
        self.clear.assert_not_called()
