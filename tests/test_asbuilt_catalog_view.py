"""Read-only rendering and filtering for the fictional catalog."""
import unittest

from fordscope.ford.fusion_2016_asbuilt import FUSION_2016_ASBUILT, SOURCE, features_at_block_line
from fordscope.ford.asbuilt_catalog_view import (
    filter_features, format_catalog, format_block_line_lookup,
)


_PANEL_BLOCK_LINES = {"902-01-01", "902-02-01", "902-03-01", "902-04-01"}

_CHIME_KEYS = {"chime_preview", "chime_style"}
_CHIME_BLOCK_LINES = {"901-02-01", "901-03-01"}


class FilterFeaturesTests(unittest.TestCase):
    def test_no_filters_returns_the_whole_catalog(self):
        result = filter_features(FUSION_2016_ASBUILT)
        self.assertEqual(len(result), len(FUSION_2016_ASBUILT))

    def test_filter_by_module_name_panel_returns_only_0x902_entries(self):
        result = filter_features(FUSION_2016_ASBUILT, module="PANEL")
        self.assertEqual(len(result), 4)
        self.assertTrue(all(f.module == "PANEL" for f in result))
        self.assertTrue(all(f.module_addr == 0x902 for f in result))
        self.assertEqual({f.block_line for f in result}, _PANEL_BLOCK_LINES)

    def test_filter_by_module_name_is_case_insensitive(self):
        result = filter_features(FUSION_2016_ASBUILT, module="panel")
        self.assertEqual({f.block_line for f in result}, _PANEL_BLOCK_LINES)
        result_mixed = filter_features(FUSION_2016_ASBUILT, module="Panel")
        self.assertEqual({f.block_line for f in result_mixed}, _PANEL_BLOCK_LINES)

    def test_filter_by_numeric_module_address_matches_the_same_set_as_the_name(self):
        by_addr_int = filter_features(FUSION_2016_ASBUILT, module=0x902)
        by_addr_hexstr = filter_features(FUSION_2016_ASBUILT, module="0x902")
        by_name = filter_features(FUSION_2016_ASBUILT, module="PANEL")
        self.assertEqual({f.key for f in by_addr_int}, {f.key for f in by_name})
        self.assertEqual({f.key for f in by_addr_hexstr}, {f.key for f in by_name})

    def test_search_chime_finds_only_two_demo_entries(self):
        result = filter_features(FUSION_2016_ASBUILT, search="chime")
        self.assertEqual({f.key for f in result}, _CHIME_KEYS)
        self.assertEqual({f.block_line for f in result}, _CHIME_BLOCK_LINES)
        self.assertNotIn("panel_density", {f.key for f in result})
        self.assertNotIn("spark_scene", {f.key for f in result})

    def test_search_is_case_insensitive_and_matches_key_too(self):
        result = filter_features(FUSION_2016_ASBUILT, search="CHIME")
        self.assertEqual({f.key for f in result}, _CHIME_KEYS)

    def test_module_and_search_combine_as_an_and_filter(self):
        result = filter_features(FUSION_2016_ASBUILT, module="PANEL", search="chime")
        self.assertEqual(result, [])

    def test_no_match_search_yields_an_empty_list_not_a_crash(self):
        result = filter_features(FUSION_2016_ASBUILT, search="nonexistent_feature_zzz")
        self.assertEqual(result, [])

    def test_no_match_module_yields_an_empty_list_not_a_crash(self):
        result = filter_features(FUSION_2016_ASBUILT, module="ZZZ")
        self.assertEqual(result, [])
        result_addr = filter_features(FUSION_2016_ASBUILT, module=0xFFF)
        self.assertEqual(result_addr, [])


class FormatCatalogHonestyTests(unittest.TestCase):
    def test_render_contains_a_known_features_block_line_caveat_and_confidence(self):
        text = format_catalog(FUSION_2016_ASBUILT)
        self.assertIn("901-02-01", text)
        self.assertIn("UNVERIFIED", text)
        self.assertIn("NEVER APPLY TO A VEHICLE", text)
        self.assertIn("synthetic", text)

    def test_render_includes_the_source_provenance_string(self):
        text = format_catalog(FUSION_2016_ASBUILT)
        self.assertIn(SOURCE, text)

    def test_render_shows_synthetic_confidence_for_a_synthetic_module_feature(self):
        text = format_catalog(FUSION_2016_ASBUILT, module="AUX")
        self.assertIn("9AF-01-01", text)
        self.assertIn("synthetic", text)

    def test_filtered_render_still_carries_every_honesty_label(self):
        text = format_catalog(FUSION_2016_ASBUILT, module="PANEL")
        self.assertIn("UNVERIFIED", text)
        self.assertIn(SOURCE, text)
        self.assertIn("synthetic", text)
        for line in _PANEL_BLOCK_LINES:
            self.assertIn(line, text)

    def test_empty_result_renders_a_clean_no_matches_message_not_a_crash(self):
        text = format_catalog(FUSION_2016_ASBUILT, search="nonexistent_feature_zzz")
        self.assertIn("no match", text.lower())
        self.assertIn("UNVERIFIED", text)
        self.assertIn(SOURCE, text)

    def test_render_shows_bits_mask_and_options_as_value_equals_meaning(self):
        text = format_catalog(FUSION_2016_ASBUILT, search="chime preview")
        self.assertIn("Xxxx xxxx xxxx", text)
        self.assertIn("1 = play", text)
        self.assertIn("0 = mute", text)

    def test_render_groups_by_module(self):
        text = format_catalog(FUSION_2016_ASBUILT, search="chime")
        lines = text.splitlines()
        first = next(i for i, l in enumerate(lines) if "901-02-01" in l or "901-03-01" in l)
        last = max(i for i, l in enumerate(lines) if "901-02-01" in l or "901-03-01" in l)
        other_modules = {"PANEL", "AUX"}
        for l in lines[first:last + 1]:
            self.assertFalse(any(m in l for m in other_modules), l)


class FormatBlockLineLookupTests(unittest.TestCase):
    """format_block_line_lookup() is the reverse-lookup renderer: given a block-line
    label (and the features_at_block_line() result for it), render a human-readable
    answer to "what is this line / does its checksum add up?" -- always honesty-
    preserving, never fabricating a specific-nibble decode it can't actually determine.
    """

    def test_renders_the_matched_feature_with_its_details(self):
        features = features_at_block_line("901-01-01")
        text = format_block_line_lookup("901-01-01", features)
        self.assertIn("demo_palette".replace("_", " "), text.lower().replace("_", " "))
        self.assertIn("Demo palette", text)
        self.assertIn("DEMO", text)
        self.assertIn("synthetic", text)
        self.assertIn("XXXX XXXX XXxx", text)
        self.assertIn("111111111161", text)
        self.assertIn("blue", text)

    def test_render_always_carries_the_honesty_header_and_source(self):
        features = features_at_block_line("901-01-01")
        text = format_block_line_lookup("901-01-01", features)
        self.assertIn("UNVERIFIED", text)
        self.assertIn("NEVER APPLY TO A VEHICLE", text)
        self.assertIn(SOURCE, text)

    def test_no_feature_at_this_block_line_prints_a_clean_reference_only_message(self):
        text = format_block_line_lookup("999-99-99", [])
        self.assertIn("no catalog feature recorded", text.lower())
        self.assertIn("reference only", text.lower())
        self.assertIn("UNVERIFIED", text)
        self.assertIn("NEVER APPLY TO A VEHICLE", text)
        self.assertIn(SOURCE, text)

    def test_render_shows_a_synthetic_modules_confidence_honestly(self):
        features = features_at_block_line("9AF-01-01")
        self.assertEqual({f.key for f in features}, {"spark_scene"})
        text = format_block_line_lookup("9AF-01-01", features)
        self.assertIn("synthetic", text)
        self.assertNotIn("confirmed", text)


if __name__ == "__main__":
    unittest.main()
