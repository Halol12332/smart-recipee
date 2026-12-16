"""Unit tests for the ingredient matcher (run: python -m pytest tests)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'backend'))

from utils.matcher import (  # noqa: E402
    PANTRY_STAPLES,
    calculate_match_normalized,
    get_recipe_recommendations,
    normalize_ingredient,
)

RECIPES = json.load(open(os.path.join(ROOT, 'backend', 'data', 'recipes.json'), encoding='utf-8'))['recipes']

# Every class the detection models can output (from the trained weights).
DETECTOR_CLASSES = [
    "anchovies", "apple", "bean_sprouts", "brocolli", "cabbage", "carrot",
    "chicken", "chili", "coconut_milk", "corn", "cucumber", "curry_leaves",
    "egg", "eggplant", "fish", "garlic", "ginger", "grape", "leafy_greens",
    "lemongrass", "lime", "onion", "orange", "pakchoy", "potato",
    "spring_onion", "tempeh", "tofu", "tomato", "turmeric",
]
# Fruit classes the detector knows but no recipe in the database uses yet.
NO_RECIPE_YET = {"apple", "grape", "orange", "broccoli"}


@pytest.mark.parametrize("raw, expected", [
    ("bean_sprouts", "bean sprout"),
    ("Bean Sprouts", "bean sprout"),
    ("fresh tomato", "tomato"),
    ("rotten  Tomatoes", "tomato"),
    ("pandan leaves", "pandan leaf"),
    ("curry_leaves", "curry leaf"),
    ("lemongrass", "lemongrass"),
    ("pakchoy", "bok choy"),
    ("bok choy", "bok choy"),
    ("anchovies", "anchovy"),
    ("ikan bilis", "anchovy"),
    ("chicken breast", "chicken"),
    ("eggs", "egg"),
    ("spring_onion", "spring onion"),
    ("sweet corn", "corn"),
    ("", ""),
])
def test_normalize(raw, expected):
    assert normalize_ingredient(raw) == expected


def test_detector_labels_match_recipe_names():
    """Each detector class should hit at least one recipe (except known gaps)."""
    unmatched = []
    for cls in DETECTOR_CLASSES:
        norm = normalize_ingredient(cls)
        hit = any(
            calculate_match_normalized([cls], r['ingredients'])['total_matched'] > 0
            for r in RECIPES
        )
        if not hit and norm not in NO_RECIPE_YET:
            unmatched.append(cls)
    assert unmatched == [], f"Detector classes with no recipe match: {unmatched}"


def test_returns_recipe_own_names():
    recipe = [{'name': 'chicken breast'}, {'name': 'pandan leaves'}, {'name': 'rice'}]
    res = calculate_match_normalized(['chicken', 'pandan leaf'], recipe)
    assert res['matched_ingredients'] == ['chicken breast', 'pandan leaves']
    assert res['missing_ingredients'] == ['rice']


def test_pantry_staples_not_counted():
    recipe = [{'name': 'egg'}, {'name': 'salt'}, {'name': 'vegetable oil'}, {'name': 'water'}]
    res = calculate_match_normalized(['egg'], recipe)
    assert res['match_percentage'] == 100.0
    assert sorted(res['pantry_ingredients']) == ['salt', 'vegetable oil', 'water']
    off = calculate_match_normalized(['egg'], recipe, assume_pantry=False)
    assert off['match_percentage'] == 25.0


def test_user_can_still_list_pantry_item():
    res = calculate_match_normalized(['salt'], [{'name': 'salt'}, {'name': 'egg'}])
    assert res['matched_ingredients'] == ['salt']
    assert res['missing_ingredients'] == ['egg']


def test_leafy_greens_covers_spinach():
    res = calculate_match_normalized(['leafy_greens'], [{'name': 'spinach'}])
    assert res['match_percentage'] == 100.0


def test_duplicate_recipe_ingredients_count_once():
    res = calculate_match_normalized(['onion'], [{'name': 'onion'}, {'name': 'red onion'}])
    assert res['total_required'] == 1 and res['match_percentage'] == 100.0


def test_detector_output_matches_like_typed_input():
    detected = ['fresh tomato', 'egg', 'bean_sprouts']
    typed = ['tomato', 'egg', 'bean sprouts']
    a = get_recipe_recommendations(detected, RECIPES)[:5]
    b = get_recipe_recommendations(typed, RECIPES)[:5]
    assert [r['id'] for r in a] == [r['id'] for r in b]
    assert a[0]['match_percentage'] > 0


def test_ranking_prefers_more_matched_on_tie():
    recipes = [
        {'id': 'a', 'name': 'A', 'cuisine': 'x', 'dietary': [], 'prepTime': 1, 'servings': 1,
         'ingredients': [{'name': 'egg'}, {'name': 'rice'}], 'instructions': []},
        {'id': 'b', 'name': 'B', 'cuisine': 'x', 'dietary': [], 'prepTime': 1, 'servings': 1,
         'ingredients': [{'name': 'egg'}, {'name': 'tomato'}, {'name': 'rice'}, {'name': 'onion'}],
         'instructions': []},
    ]
    out = get_recipe_recommendations(['egg', 'tomato'], recipes)
    assert [r['id'] for r in out] == ['b', 'a']  # both 50%, B uses 2 of user's items


def test_pantry_set_is_small():
    assert PANTRY_STAPLES == {'salt', 'sugar', 'water', 'ice', 'oil', 'pepper'}
