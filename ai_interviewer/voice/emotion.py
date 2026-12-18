"""
voice/emotion.py — Basic Emotion Detection
───────────────────────────────────────────
Uses TextBlob sentiment analysis to classify user input as:
  • Positive  (confident, enthusiastic)
  • Neutral   (factual, measured)
  • Negative  (uncertain, anxious)

Also provides a confidence indicator and emoji mapping.
"""

from textblob import TextBlob


# ── Emotion categories ────────────────────────────────────────────────────────

EMOTIONS = {
    "positive":  {"emoji": "😊", "label": "Confident",  "color": "#22c55e"},
    "neutral":   {"emoji": "😐", "label": "Measured",    "color": "#64748b"},
    "negative":  {"emoji": "😟", "label": "Uncertain",   "color": "#f59e0b"},
}


def detect_emotion(text: str) -> dict:
    """
    Analyze text sentiment and return emotion metadata.

    Args:
        text: User's spoken or typed input.

    Returns:
        Dict with keys: emotion, emoji, label, color, polarity, subjectivity
    """
    if not text or not text.strip():
        return {
            "emotion": "neutral",
            **EMOTIONS["neutral"],
            "polarity": 0.0,
            "subjectivity": 0.0,
        }

    blob = TextBlob(text)
    polarity = blob.sentiment.polarity          # -1.0 to 1.0
    subjectivity = blob.sentiment.subjectivity  # 0.0 to 1.0

    # Classify
    if polarity > 0.15:
        emotion = "positive"
    elif polarity < -0.15:
        emotion = "negative"
    else:
        emotion = "neutral"

    return {
        "emotion": emotion,
        **EMOTIONS[emotion],
        "polarity": round(polarity, 3),
        "subjectivity": round(subjectivity, 3),
    }


def emotion_summary(text: str) -> str:
    """
    One-line human-readable emotion summary.
    Example: "😊 Confident (polarity: 0.45)"
    """
    e = detect_emotion(text)
    return f"{e['emoji']} {e['label']} (polarity: {e['polarity']})"
