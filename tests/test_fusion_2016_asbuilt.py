"""Offline synthetic catalog filtering, provenance and checksum arithmetic."""
import re
import unittest

from fordscope.ford import fusion_2016, FUSION_2016_ASBUILT, AsBuiltFeatureRef, additive_checksum
from fordscope.ford.fusion_2016_asbuilt import (
    SOURCE, parse_hex_bytes, verify_full_line, features_at_block_line,
)

REGISTRY = {m.address: m.confidence for m in fusion_2016.FUSION_2016_MODULES}


class CatalogHonestyTests(unittest.TestCase):
    def test_catalog_nonempty_with_unique_keys(self):
        self.assertTrue(FUSION_2016_ASBUILT)
        keys = [f.key for f in FUSION_2016_ASBUILT]
        self.assertEqual(len(keys), len(set(keys)), "duplicate feature keys")

    def test_every_entry_is_unverified_and_sourced(self):
        self.assertIn("UNVERIFIED", SOURCE)
        self.assertIn("FordScope synthetic demo", SOURCE)
        for f in FUSION_2016_ASBUILT:
            self.assertFalse(f.verified, f"{f.key} must not be marked verified")
            self.assertIn("UNVERIFIED", f.note.upper() + SOURCE, f"{f.key} missing caveat")

    def test_examples_have_no_model_year(self):
        self.assertTrue(all(f.my == "none" for f in FUSION_2016_ASBUILT))


class CatalogConsistencyTests(unittest.TestCase):
    def test_labels_cannot_overlap_the_11_bit_diagnostic_profile(self):
        for f in FUSION_2016_ASBUILT:
            self.assertGreater(f.module_addr, 0x7FF)
            self.assertNotIn(f.module_addr, REGISTRY)
            self.assertEqual(f.module_confidence, "synthetic")

    def test_three_groups_and_eight_unique_labels(self):
        self.assertEqual({f.module for f in FUSION_2016_ASBUILT}, {"DEMO", "PANEL", "AUX"})
        self.assertEqual(len({f.block_line for f in FUSION_2016_ASBUILT}), 8)

    def test_block_label_matches_module_address(self):
        for f in FUSION_2016_ASBUILT:
            mod = f.block_line.split("-")[0]
            self.assertEqual(int(mod, 16), f.module_addr, f"{f.key}: label vs module_addr")
            hi, lo, _block, _line = f.address_bytes()
            self.assertEqual((hi << 8) | lo, f.module_addr, f"{f.key}: address_bytes")

    def test_option_values_are_valid_hex_with_meanings(self):
        for f in FUSION_2016_ASBUILT:
            self.assertTrue(f.options, f"{f.key} has no options")
            for value, meaning in f.options:
                int(value, 16)
                self.assertTrue(meaning.strip(), f"{f.key} option {value!r} has no meaning")


class AdditiveChecksumTests(unittest.TestCase):
    def test_checksum_matches_the_documented_example(self):
        self.assertEqual(additive_checksum("760-01-04", bytes([0x37, 0x33])), 0xD6)

    def test_every_full_line_value_has_a_correct_checksum(self):
        checked = 0
        for f in FUSION_2016_ASBUILT:
            if f.kind != "full_line":
                continue
            for value, meaning in f.options:
                raw = bytes.fromhex(value)
                self.assertEqual(len(raw), 6, f"{f.key} {value!r}: expected 6 bytes")
                data, checksum = raw[:-1], raw[-1]
                self.assertEqual(
                    additive_checksum(f.block_line, data), checksum,
                    f"{f.key} option {value!r} ({meaning}) fails the additive checksum",
                )
                checked += 1
        self.assertGreaterEqual(checked, 8, "expected several full-line values to validate")


class ParseHexBytesTests(unittest.TestCase):
    """Flexible hex-bytes parsing for the CLI tool -- accepts both a bare run of hex
    digits and space-separated byte pairs, and cleanly rejects malformed input rather
    than crashing or silently truncating."""

    def test_parses_a_bare_hex_run(self):
        self.assertEqual(parse_hex_bytes("0101010101"), bytes([0x01] * 5))

    def test_parses_space_separated_bytes(self):
        self.assertEqual(parse_hex_bytes("01 01 01 01 01"), bytes([0x01] * 5))

    def test_bare_and_spaced_forms_agree(self):
        self.assertEqual(parse_hex_bytes("3733"), parse_hex_bytes("37 33"))
        self.assertEqual(parse_hex_bytes("3733"), bytes([0x37, 0x33]))

    def test_odd_length_hex_raises_valueerror_not_crash(self):
        with self.assertRaises(ValueError):
            parse_hex_bytes("373")

    def test_non_hex_characters_raise_valueerror(self):
        with self.assertRaises(ValueError):
            parse_hex_bytes("37ZZ")

    def test_empty_input_raises_valueerror(self):
        with self.assertRaises(ValueError):
            parse_hex_bytes("")
        with self.assertRaises(ValueError):
            parse_hex_bytes("   ")


class VerifyFullLineTests(unittest.TestCase):
    """verify_full_line() re-derives the additive checksum over a full line value
    (label + data bytes + trailing checksum byte) and reports match/mismatch --
    hand-derived expectations, independent of the catalog data or the implementation."""

    def test_known_valid_full_line_reports_valid_with_matching_expected_byte(self):
        result = verify_full_line("901-01-01", "111111111161")
        self.assertTrue(result.valid)
        self.assertEqual(result.expected_checksum, 0x61)
        self.assertEqual(result.actual_checksum, 0x61)

    def test_flipped_data_byte_reports_invalid_with_the_correct_expected_byte(self):
        result = verify_full_line("901-01-01", "121111111161")
        self.assertFalse(result.valid)
        self.assertEqual(result.expected_checksum, 0x62)
        self.assertEqual(result.actual_checksum, 0x61)

    def test_documented_example_line_is_valid(self):
        result = verify_full_line("760-01-04", "3733D6")
        self.assertTrue(result.valid)
        self.assertEqual(result.expected_checksum, 0xD6)

    def test_accepts_spaced_hex_in_the_full_line_value(self):
        result = verify_full_line("901-01-01", "11 11 11 11 11 61")
        self.assertTrue(result.valid)
        self.assertEqual(result.expected_checksum, 0x61)

    def test_full_line_shorter_than_a_checksum_byte_raises_valueerror(self):
        with self.assertRaises(ValueError):
            verify_full_line("901-01-01", "")

    def test_malformed_label_with_no_dashes_raises_valueerror(self):
        with self.assertRaises(ValueError):
            verify_full_line("not-a-label-at-all-nope", "111111111161")
        with self.assertRaises(ValueError):
            verify_full_line("901", "111111111161")

    def test_odd_length_hex_in_full_line_raises_valueerror(self):
        with self.assertRaises(ValueError):
            verify_full_line("901-01-01", "1111111111A")


class FeaturesAtBlockLineTests(unittest.TestCase):
    """Check reverse lookup independently of the rendering code."""

    def test_known_block_line_returns_the_matching_feature(self):
        result = features_at_block_line("901-01-01")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].key, "demo_palette")
        self.assertEqual(result[0].module, "DEMO")

    def test_a_different_known_block_line_returns_its_own_feature(self):
        result = features_at_block_line("901-02-01")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].key, "chime_preview")

    def test_lookup_is_case_and_space_insensitive(self):
        canonical = features_at_block_line("9AF-01-01")
        self.assertEqual(len(canonical), 1)
        self.assertEqual(canonical[0].key, "spark_scene")
        lower = features_at_block_line("9af-01-01")
        self.assertEqual({f.key for f in lower}, {f.key for f in canonical})
        padded = features_at_block_line("  9AF-01-01  ")
        self.assertEqual({f.key for f in padded}, {f.key for f in canonical})
        mixed = features_at_block_line("  9af-01-01 ")
        self.assertEqual({f.key for f in mixed}, {f.key for f in canonical})

    def test_unknown_block_line_returns_empty_list_not_a_crash(self):
        result = features_at_block_line("999-99-99")
        self.assertEqual(result, [])

    def test_empty_or_whitespace_block_line_returns_empty_list_not_a_crash(self):
        self.assertEqual(features_at_block_line(""), [])
        self.assertEqual(features_at_block_line("   "), [])

    def test_garbage_block_line_returns_empty_list_not_a_crash(self):
        self.assertEqual(features_at_block_line("not-a-real-label-at-all-nope"), [])
        self.assertEqual(features_at_block_line("!!!"), [])

    def test_default_catalog_argument_is_the_full_demo_catalog(self):
        result = features_at_block_line("901-01-01")
        self.assertEqual({f.key for f in result}, {"demo_palette"})

    def test_custom_catalog_argument_is_honored_and_does_not_leak_the_default(self):
        narrowed = tuple(f for f in FUSION_2016_ASBUILT if f.key != "demo_palette")
        self.assertEqual(features_at_block_line("901-01-01", catalog=narrowed), [])
        self.assertEqual(
            {f.key for f in features_at_block_line("901-02-01", catalog=narrowed)},
            {"chime_preview"},
        )


if __name__ == "__main__":
    unittest.main()
