import re
from difflib import SequenceMatcher


# ============================================================
# INGREDIENT NORMALIZATION
# ============================================================

# Words the detector / freshness classifier put in front of a name.
# "fresh tomato" and "rotten tomato" are both still "tomato" for matching.
_STATE_PREFIXES = ('fresh', 'rotten', 'spoiled', 'raw')

# Irregular plurals. Applied to the LAST word only, so
# "pandan leaves" -> "pandan leaf" and "curry leaves" -> "curry leaf".
_IRREGULAR_PLURALS = {
    'leaves': 'leaf',
    'tomatoes': 'tomato',
    'potatoes': 'potato',
    'chilies': 'chili',
    'chillies': 'chili',
    'chillis': 'chili',
    'anchovies': 'anchovy',
    'berries': 'berry',
}

# Words that end in "s" but are not plurals. Without this,
# "lemongrass" became "lemongras".
_NOT_PLURAL = {
    'lemongrass', 'grass', 'asparagus', 'hummus', 'couscous',
    'molasses', 'swiss', 'citrus',
}

# Different names for the same ingredient -> one canonical name.
# Keys are matched AFTER de-pluralisation.
_ALIASES = {
    # Poultry
    'chicken breast': 'chicken', 'chicken thigh': 'chicken',
    'chicken drumstick': 'chicken', 'chicken wing': 'chicken',
    'chicken meat': 'chicken',
    # Onion
    'red onion': 'onion', 'white onion': 'onion', 'yellow onion': 'onion',
    'brown onion': 'onion', 'spanish onion': 'onion', 'big onion': 'onion',
    'scallion': 'spring onion', 'green onion': 'spring onion',
    # Tomato
    'cherry tomato': 'tomato', 'roma tomato': 'tomato', 'plum tomato': 'tomato',
    'beef tomato': 'tomato', 'vine tomato': 'tomato',
    # Rice
    'white rice': 'rice', 'brown rice': 'rice', 'jasmine rice': 'rice',
    'basmati rice': 'rice', 'long grain rice': 'rice', 'regular rice': 'rice',
    # Oil
    'olive oil': 'oil', 'vegetable oil': 'oil', 'cooking oil': 'oil',
    'canola oil': 'oil',
    # Pepper
    'black pepper': 'pepper', 'white pepper': 'pepper', 'ground pepper': 'pepper',
    # Chili
    'chilli': 'chili', 'dried chili': 'chili', 'red chili': 'chili',
    'green chili': 'chili', 'chili pepper': 'chili', 'dried chili flake': 'chili',
    'bird eye chili': 'chili',
    # Detector class names that differ from recipe wording
    'ikan bilis': 'anchovy', 'dried anchovy': 'anchovy',
    'pakchoy': 'bok choy', 'pak choy': 'bok choy', 'bok choi': 'bok choy',
    'brocolli': 'broccoli',
    'sweet corn': 'corn',
    'leafy green': 'leafy greens',
    # Seafood
    'freshwater prawn': 'prawn', 'shrimp': 'prawn',
    'mackerel fish': 'fish', 'mackerel': 'fish', 'tuna fish': 'fish',
    'tuna': 'fish', 'fish fillet': 'fish',
}

# A user ingredient that also covers other recipe ingredients.
# e.g. the detector's "leafy greens" class should satisfy spinach / kangkung.
_COVERS = {
    'leafy greens': {'spinach', 'kangkung', 'lettuce', 'bok choy'},
    'turmeric': {'turmeric powder'},
    'lime': {'lime juice'},
    'coconut': {'grated coconut'},
    'mushroom': {'shiitake mushroom', 'enoki mushroom'},
}

# Basic pantry staples most kitchens already have. They are not counted
# against a recipe's match score (otherwise salt/oil/water would make every
# recipe look like a poor match), but are still returned separately.
PANTRY_STAPLES = {'salt', 'sugar', 'water', 'ice', 'oil', 'pepper'}


def _singularize(word):
    if word in _NOT_PLURAL:
        return word
    if word in _IRREGULAR_PLURALS:
        return _IRREGULAR_PLURALS[word]
    if len(word) > 3 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')):
        return word[:-1]
    return word


def normalize_ingredient(ingredient_name):
    """
    Normalize an ingredient name to a canonical form for matching.

    Handles: case/whitespace, underscores from model class names
    ("bean_sprouts"), freshness prefixes ("fresh tomato"), plurals on the
    last word ("pandan leaves"), and known aliases ("pakchoy" -> "bok choy").
    """
    ingredient = str(ingredient_name or '').lower().replace('_', ' ')
    ingredient = re.sub(r'\s+', ' ', ingredient).strip()

    # Strip freshness / state prefixes added by the detection pipeline
    words = ingredient.split(' ')
    while len(words) > 1 and words[0] in _STATE_PREFIXES:
        words = words[1:]

    # De-pluralise the last word only
    if words and words[0]:
        words[-1] = _singularize(words[-1])
    ingredient = ' '.join(words)

    return _ALIASES.get(ingredient, ingredient)


def _user_coverage(user_ingredients):
    """Set of canonical recipe ingredients the user's items satisfy."""
    covered = set()
    for ing in user_ingredients:
        norm = normalize_ingredient(ing)
        if norm:
            covered.add(norm)
            covered |= _COVERS.get(norm, set())
    return covered


# ============================================================
# FUZZY MATCHING FUNCTIONS
# ============================================================

def fuzzy_similarity(str1, str2):
    """
    Calculate similarity between two strings using SequenceMatcher.
    
    Args:
        str1: First string
        str2: Second string
        
    Returns:
        Similarity score (0.0 to 1.0)
    """
    return SequenceMatcher(None, str1.lower(), str2.lower()).ratio()


def fuzzy_match(ingredient, recipe_ingredient, threshold=0.85):
    """
    Check if two ingredients match using fuzzy string matching.
    
    Args:
        ingredient: User ingredient
        recipe_ingredient: Recipe ingredient
        threshold: Minimum similarity score (default 0.85 = 85%)
        
    Returns:
        True if ingredients are similar enough, False otherwise
    """
    similarity = fuzzy_similarity(ingredient, recipe_ingredient)
    return similarity >= threshold


# ============================================================
# MATCHER 1: EXACT MATCHING (Baseline)
# ============================================================

def calculate_match_exact(user_ingredients, recipe_ingredients):
    """
    Basic exact string matching (case-insensitive).
    Baseline matcher for comparison.
    """
    user_set = set(ing.lower().strip() for ing in user_ingredients)
    recipe_names = [ing['name'].lower().strip() for ing in recipe_ingredients]
    recipe_set = set(recipe_names)
    
    matched = user_set.intersection(recipe_set)
    missing = recipe_set - user_set
    
    if len(recipe_set) == 0:
        match_percentage = 0
    else:
        match_percentage = (len(matched) / len(recipe_set)) * 100
    
    return {
        'match_percentage': round(match_percentage, 1),
        'matched_ingredients': list(matched),
        'missing_ingredients': list(missing),
        'total_required': len(recipe_set),
        'total_matched': len(matched)
    }


# ============================================================
# MATCHER 2: NORMALIZATION MATCHING (Your Main Approach)
# ============================================================

def calculate_match_normalized(user_ingredients, recipe_ingredients, assume_pantry=True):
    """
    Ingredient matching with normalization (the app's default matcher).

    - Handles naming variations ('chicken breast' -> 'chicken',
      'bean_sprouts' -> 'bean sprout', 'fresh tomato' -> 'tomato').
    - Returns the recipe's OWN ingredient names in matched / missing lists,
      so the UI can show and highlight them exactly as written.
    - If assume_pantry is True, basic staples (salt, oil, water...) are
      left out of the score and returned in 'pantry_ingredients'.
    """
    covered = _user_coverage(user_ingredients)

    matched, missing, pantry = [], [], []
    seen = set()
    for ing in recipe_ingredients:
        original = str(ing['name']).strip()
        norm = normalize_ingredient(original)
        if not norm or norm in seen:  # duplicates count once
            continue
        seen.add(norm)
        if norm in covered:
            matched.append(original)
        elif assume_pantry and norm in PANTRY_STAPLES:
            pantry.append(original)
        else:
            missing.append(original)

    total_required = len(matched) + len(missing)
    match_percentage = (len(matched) / total_required * 100) if total_required else 0

    return {
        'match_percentage': round(match_percentage, 1),
        'matched_ingredients': matched,
        'missing_ingredients': missing,
        'pantry_ingredients': pantry,
        'total_required': total_required,
        'total_matched': len(matched)
    }


# ============================================================
# MATCHER 3: FUZZY MATCHING
# ============================================================

def calculate_match_fuzzy(user_ingredients, recipe_ingredients, threshold=0.85):
    """
    Ingredient matching using fuzzy string similarity.
    Handles typos and slight variations.
    
    Args:
        user_ingredients: List of user ingredients
        recipe_ingredients: List of recipe ingredient dicts
        threshold: Similarity threshold (default 0.85 = 85% similar)
    """
    user_list = [ing.lower().strip() for ing in user_ingredients]
    recipe_list = [(ing['name'].lower().strip(), ing['name']) for ing in recipe_ingredients]
    
    matched = []
    missing = []
    
    for recipe_ing, original_name in recipe_list:
        found = False
        for user_ing in user_list:
            if fuzzy_match(user_ing, recipe_ing, threshold):
                matched.append(recipe_ing)
                found = True
                break
        
        if not found:
            missing.append(recipe_ing)
    
    # Calculate percentage
    total_required = len(recipe_list)
    if total_required == 0:
        match_percentage = 0
    else:
        match_percentage = (len(matched) / total_required) * 100
    
    return {
        'match_percentage': round(match_percentage, 1),
        'matched_ingredients': matched,
        'missing_ingredients': missing,
        'total_required': total_required,
        'total_matched': len(matched)
    }


# ============================================================
# MATCHER 4: HYBRID APPROACH (Normalization + Fuzzy)
# ============================================================

def calculate_match_hybrid(user_ingredients, recipe_ingredients, fuzzy_threshold=0.85):
    """
    Hybrid matching: Try normalization first, then fuzzy matching.
    Best of both worlds.
    
    Strategy:
    1. Normalize ingredients
    2. Try exact match on normalized
    3. If no match, try fuzzy matching
    """
    # Step 1: Normalize
    user_normalized = [normalize_ingredient(ing) for ing in user_ingredients]
    user_set = set(user_normalized)
    
    recipe_normalized = [(normalize_ingredient(ing['name']), ing['name']) 
                         for ing in recipe_ingredients]
    
    matched = []
    missing = []
    
    for norm_ing, original_name in recipe_normalized:
        # Try exact match on normalized
        if norm_ing in user_set:
            matched.append(norm_ing)
        else:
            # Try fuzzy match as fallback
            found = False
            for user_ing in user_normalized:
                if fuzzy_match(user_ing, norm_ing, fuzzy_threshold):
                    matched.append(norm_ing)
                    found = True
                    break
            
            if not found:
                missing.append(norm_ing)
    
    # Calculate percentage
    total_required = len(recipe_normalized)
    if total_required == 0:
        match_percentage = 0
    else:
        match_percentage = (len(matched) / total_required) * 100
    
    return {
        'match_percentage': round(match_percentage, 1),
        'matched_ingredients': matched,
        'missing_ingredients': missing,
        'total_required': total_required,
        'total_matched': len(matched)
    }

# ============================================================
# MATCHER 5: JACCARD SIMILARITY
# ============================================================

def calculate_match_jaccard(user_ingredients, recipe_ingredients):
    """
    Ingredient matching using Jaccard Similarity.
    
    Jaccard Similarity = |A ∩ B| / |A ∪ B|
    
    Unlike normalized matching which only considers recipe ingredients
    as the denominator, Jaccard penalises both missing recipe ingredients
    AND excess user ingredients that are not needed.
    
    Reference: Jaccard, P. (1912). The distribution of flora in the
    alpine zone. New Phytologist, 11(2), 37-50.
    """
    user_set = set(normalize_ingredient(ing) for ing in user_ingredients)
    recipe_set = set(normalize_ingredient(ing['name']) for ing in recipe_ingredients)

    if not recipe_set:
        return {
            'match_percentage': 0,
            'matched_ingredients': [],
            'missing_ingredients': [],
            'total_required': 0,
            'total_matched': 0
        }

    intersection = user_set.intersection(recipe_set)
    union = user_set.union(recipe_set)

    jaccard_score = len(intersection) / len(union)
    match_percentage = jaccard_score * 100

    missing = recipe_set - user_set

    return {
        'match_percentage': round(match_percentage, 1),
        'matched_ingredients': list(intersection),
        'missing_ingredients': list(missing),
        'total_required': len(recipe_set),
        'total_matched': len(intersection)
    }

# ============================================================
# MAIN RECOMMENDATION FUNCTION
# ============================================================

def get_recipe_recommendations(user_ingredients, recipes, min_match=0, method='normalized',
                               assume_pantry=True):
    """
    Get recipe recommendations based on ingredient matching.
    
    Args:
        user_ingredients: List of ingredients user has
        recipes: List of recipe objects
        min_match: Minimum match percentage to include (default: 0)
        method: Matching method to use
                'exact' - Basic exact matching
                'normalized' - With ingredient normalization (recommended)
                'fuzzy' - Fuzzy string matching
                'hybrid' - Combination of normalized + fuzzy
        
    Returns:
        List of recipes with match information, sorted by match percentage
    """
    # Select matching function based on method
    matchers = {
        'exact': calculate_match_exact,
        'normalized': calculate_match_normalized,
        'fuzzy': calculate_match_fuzzy,
        'hybrid': calculate_match_hybrid,
        'jaccard': calculate_match_jaccard
    }
    
    if method not in matchers:
        raise ValueError(f"Invalid method '{method}'. Choose from: {list(matchers.keys())}")
    
    matcher_func = matchers[method]
    recommendations = []
    
    for recipe in recipes:
        if method == 'normalized':
            match_info = matcher_func(user_ingredients, recipe['ingredients'],
                                      assume_pantry=assume_pantry)
        else:
            match_info = matcher_func(user_ingredients, recipe['ingredients'])
        
        # Only include if meets minimum match threshold
        if match_info['match_percentage'] >= min_match:
            recommendation = {
                'id': recipe['id'],
                'name': recipe['name'],
                'cuisine': recipe['cuisine'],
                'dietary': recipe['dietary'],
                'difficulty': recipe.get('difficulty', 'medium'),
                'image': recipe.get('image', ''),
                'prepTime': recipe['prepTime'],
                'servings': recipe['servings'],
                'match_percentage': match_info['match_percentage'],
                'matched_ingredients': match_info['matched_ingredients'],
                'missing_ingredients': match_info['missing_ingredients'],
                'pantry_ingredients': match_info.get('pantry_ingredients', []),
                'total_required': match_info['total_required'],
                'total_matched': match_info['total_matched'],
                'ingredients': recipe['ingredients'],
                'instructions': recipe['instructions'],
                'nutrition': recipe.get('nutrition'),
                'user_added': recipe.get('user_added', False)
            }
            recommendations.append(recommendation)
    
    # Sort by match percentage, then by how many of the user's items are used,
    # then by fewest missing items (highest / most useful first)
    recommendations.sort(
        key=lambda x: (x['match_percentage'], x['total_matched'], -len(x['missing_ingredients'])),
        reverse=True,
    )
    
    return recommendations