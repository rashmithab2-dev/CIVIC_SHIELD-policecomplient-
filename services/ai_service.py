import re
from difflib import SequenceMatcher

CATEGORY_RULES = {
    "Theft": ("stolen|theft|robbery|snatched|pickpocket|mobile phone|wallet"),
    "Cybercrime": ("online scam|phishing|hacked|account|cyber|fraudulent website|otp"),
    "Missing Person": ("missing person|missing child|not found|kidnapped|disappeared"),
    "Lost Documents": ("lost document|lost aadhaar|lost passport|lost certificate|lost licence"),
    "Harassment": ("harassment|threat|threatened|abused|stalking|bullying"),
    "Fraud": ("cheated|fraud|fake payment|money scam|not returned|unauthorized transaction"),
    "Property Disputes": ("property|land dispute|boundary|tenant|eviction|ownership"),
}


def classify_complaint(description):
    text = (description or "").lower()
    scores = {}
    for category, pattern in CATEGORY_RULES.items():
        scores[category] = sum(1 for word in re.findall(pattern, text))
    category = max(scores, key=scores.get)
    return category if scores[category] > 0 else "Other"


def summarize_complaint(description, max_words=40):
    text = re.sub(r"\s+", " ", (description or "").strip())
    if not text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    summary = sentences[0]
    if len(summary.split()) > max_words:
        summary = " ".join(summary.split()[:max_words]) + "..."
    elif len(sentences) > 1:
        candidate = summary + " " + sentences[1]
        if len(candidate.split()) <= max_words:
            summary = candidate
    return summary


def suggest_priority(description, category):
    text = (description or "").lower()
    urgent_terms = ("kidnapped", "missing child", "life threat", "weapon", "bomb", "extortion")
    high_terms = ("stolen", "hacked", "harassment", "threat", "cyber", "money")
    if any(term in text for term in urgent_terms):
        return "Urgent"
    if any(term in text for term in high_terms):
        return "High"
    if category in ("Fraud", "Cybercrime", "Missing Person"):
        return "Medium"
    return "Normal"


def find_duplicates(description, complaints, threshold=0.55):
    matches = []
    for complaint in complaints:
        score = SequenceMatcher(None, description.lower(), complaint.description.lower()).ratio()
        if score >= threshold:
            matches.append((complaint, round(score, 2)))
    return sorted(matches, key=lambda item: item[1], reverse=True)


def chatbot_reply(message):
    text = (message or "").lower()
    if any(word in text for word in ("register", "submit", "complaint")):
        return "Sign in as a citizen, open Submit Complaint, enter the incident details and upload supporting evidence. You will receive a CIVICSHIELD reference number."
    if any(word in text for word in ("document", "evidence", "photo", "upload")):
        return "Use the complaint evidence page to upload images or documents. The system validates file type and size and calculates a SHA-256 integrity hash."
    if "track" in text:
        return "Open My Complaints or enter your reference number in Complaint Tracking after signing in. The timeline shows submitted, assigned, investigation and resolution events."
    if any(word in text for word in ("status", "resolved", "assigned", "pending")):
        return "Submitted means it is newly received, Assigned is waiting for an officer, Investigation in Progress is being handled, and Resolved or Closed indicates completion."
    if any(word in text for word in ("support", "contact", "station", "help")):
        return "Use the station locator for general demonstration information. In a real emergency, contact the appropriate official emergency service. This prototype is not an official police service."
    return "I can help with registering complaints, evidence uploads, tracking and complaint statuses. This is a prototype assistant, not a police officer or emergency service."
