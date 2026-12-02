import copy
from models import EMPTY
from demo_dialogue import EXTENSIONS
from documents import SAMPLE_TOPIC, required_topics

SCENARIOS = {
    "Manufacturing": {
        "project": "Warehouse Management System", "client": "Northstar Components",
        "objective": "Understand receiving, stock visibility and inventory reconciliation.",
        "lines": [
            "Today we're mapping receiving and stock visibility for the new warehouse system.",
            "Warehouse operators must scan incoming pallets and record the quantity received against a purchase order.",
            "The system must show available stock by bin location to warehouse supervisors.",
            "How quickly do stock changes need to appear for supervisors?",
            "After a receipt posts, bin balances must update within 60 seconds.",
            "Receipts with quantities above the purchase order need supervisor approval.",
        ],
        "titles": ["Scan incoming pallets", "Stock visibility by bin", "60-second stock updates"],
        "question": "How quickly should stock balances update after a receipt?",
        "rule": "Receipts above the purchase order quantity require supervisor approval.",
        "open": "Which roles may approve a receipt exception?",
    },
    "IT": {
        "project": "Employee Service Desk", "client": "Alder Digital",
        "objective": "Define ticket intake, routing and employee access.",
        "lines": [
            "We need to understand employee ticket intake and the support team's workflow.",
            "Employees must be able to submit service requests through a self-service portal.",
            "The platform must route tickets to support queues based on request category.",
            "Which identity system should employees use to sign in?",
            "The portal must support single sign-on using Microsoft Entra ID.",
            "Only support leads can change a ticket's assigned queue after intake.",
        ],
        "titles": ["Self-service ticket intake", "Category-based routing", "Single sign-on"],
        "question": "Which identity provider should the portal support?",
        "rule": "Only support leads can change a ticket's assigned queue after intake.",
        "open": "Which categories and queues are needed at launch?",
    },
    "Retail": {
        "project": "Inventory and Order Management", "client": "Juniper Retail",
        "objective": "Clarify omnichannel stock visibility and order fulfilment.",
        "lines": [
            "Let's define what store teams need to see and do for online orders.",
            "Store staff must see available inventory by SKU across all stores.",
            "Online orders must reserve stock at the fulfilment location when payment succeeds.",
            "When should the system release a reservation for a cancelled order?",
            "Cancelled order reservations must be released within five minutes of cancellation.",
            "Orders already dispatched must follow the returns process when cancellation is requested.",
        ],
        "titles": ["Cross-store inventory visibility", "Reserve paid orders", "Five-minute reservation release"],
        "question": "How quickly should cancelled reservations be released?",
        "rule": "Dispatched orders follow the returns process when cancellation is requested.",
        "open": "Which system supplies successful payment events?",
    },
}

def segment_count(industry):
    return len(SCENARIOS[industry]["lines"]) + len(EXTENSIONS[industry]["lines"])

def segment(industry, index):
    opening = SCENARIOS[industry]["lines"]
    if index < len(opening):
        speaker, text = (1 if index in (0, 3) else 2), opening[index]
    else:
        speaker, text = EXTENSIONS[industry]["lines"][index - len(opening)]
    return {"id": index + 1, "speaker": speaker, "at": index * 8, "text": text}

def analyse_demo(meeting):
    data = copy.deepcopy(EMPTY)
    scenario = SCENARIOS[meeting["industry"]]
    count = len(meeting["transcript"])
    if count:
        data["summary"] = scenario["lines"][0]
        data["objectives"] = [scenario["objective"]]
    extension = EXTENSIONS[meeting["industry"]]
    opening = [(position, title, "Non-functional" if position == 5 and meeting["industry"] != "IT" else "Functional")
               for position, title in zip((2, 3, 5), scenario["titles"])]
    for index, (position, title, category) in enumerate(opening + extension["requirements"]):
        if count < position:
            break
        evidence = {"segment": position, "quote": segment(meeting["industry"], position - 1)["text"]}
        data["requirements"].append(dict(
            id=f"REQ-{index+1:03}", title=title, description=evidence["quote"], category=category,
            priority=None, evidence=[evidence], status="Confirmed", approved=False))
    if count >= 3:
        question = scenario["question"]
        answered = count >= 5
        data["questions"].append(dict(id="Q-001", question=question, reason="Clarify the implementation target.",
            requirement="REQ-002", priority="High", status="Answered" if answered else "Open", guideline_topic=None,
            evidence=[{"segment": 5, "quote": scenario["lines"][4]}] if answered else []))
        if not answered:
            data["missing"].append(question)
    if count >= 6:
        data["rules"] = [scenario["rule"]]
        data["missing"].append(scenario["open"])
        data["questions"].append(dict(id="Q-002", question=scenario["open"], reason="Confirm the operational details.",
            requirement=None, priority="Medium", status="Open", evidence=[], guideline_topic=None))
    if count >= 11:
        data["constraints"] = [extension["constraint"]]
    if count >= 10:
        answered = count >= 14
        question = extension["trigger"]
        data["questions"].append(dict(id="Q-003", question=question, reason="A workshop participant flagged this as undecided.",
            requirement=None, priority="High", status="Answered" if answered else "Open", guideline_topic=None,
            evidence=[{"segment": 14, "quote": segment(meeting["industry"], 13)["text"]}] if answered else []))
        if not answered:
            data["missing"].append(question)
    if count >= 15:
        question = extension["unresolved"]
        data["missing"].append(question)
        data["questions"].append(dict(id="Q-004", question=question, reason="The decision is still with another team.",
            requirement=None, priority="Medium", status="Open", evidence=[], guideline_topic=None))
    if count >= 14 and meeting["industry"] == "Manufacturing":
        data["rules"].append(segment("Manufacturing", 13)["text"])
    if count >= 12 and meeting["industry"] == "Retail":
        data["rules"].append(segment("Retail", 11)["text"])
    if count >= 6:
        topics = [SAMPLE_TOPIC] if meeting.get("sample_guidelines") else required_topics(meeting.get("guidelines", ""))
        erp_question = "Which ERP system must " + {
            "Manufacturing": "receive inventory movements and receipt confirmations",
            "IT": "exchange employee or cost-centre data with the service desk",
            "Retail": "exchange stock and order updates with the retail platform",
        }[meeting["industry"]] + ", if any?"
        for index, topic in enumerate(topics, start=5):
            question = erp_question if topic.casefold() == SAMPLE_TOPIC.casefold() else f"What should the BRD record about {topic}?"
            data["missing"].append(topic)
            data["questions"].append(dict(
                id=f"Q-{index:03}", question=question, reason="The BRD guidelines require this topic. Verify coverage before approval.",
                requirement=None, priority="High", status="Open", evidence=[], guideline_topic=topic))
    return data
