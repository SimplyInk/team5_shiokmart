"""Test refund eligibility checking (3-layer logic in tools.py)."""

import pytest
from datetime import datetime, timedelta
from shiokmart.tools import EnquiryTools, ToolResult
from shiokmart.data import CommerceRepository, LocalSources


class TestRefundEligibilityCheck:
    """Test the refund_eligibility_check method with 3-layer logic."""

    def test_layer1_already_approved_refund(self, mocker):
        """Layer 1: Refund already approved."""
        # Mock the repository to return an approved refund
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = [
            {"status": "APPROVED", "refund_amount": 25.50}
        ]
        mock_repo.order.return_value = {}  # Won't be called
        
        mock_sources = mocker.Mock(spec=LocalSources)
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Where is my refund?")
        
        assert result.outcome == "already_approved"
        assert "$25.50" in result.answer
        assert "refunds:database" in result.sources

    def test_layer1_pending_refund(self, mocker):
        """Layer 1: Refund pending review."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = [
            {"status": "PENDING", "refund_amount": 25.50}
        ]
        
        mock_sources = mocker.Mock(spec=LocalSources)
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Is my refund approved?")
        
        assert result.outcome == "pending_review"
        assert "under review" in result.answer

    def test_layer1_already_rejected_refund(self, mocker):
        """Layer 1: Refund already rejected."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = [
            {"status": "REJECTED", "reason": "outside policy window"}
        ]
        
        mock_sources = mocker.Mock(spec=LocalSources)
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Can I get a refund?")
        
        assert result.outcome == "already_rejected"
        assert "previously reviewed" in result.answer

    def test_layer2_courier_lost_claim(self, mocker):
        """Layer 2: Courier marked order as lost."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []  # No existing refund
        mock_repo.order.return_value = {}  # Won't be called
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = [
            {"delivery_status": "LOST_CLAIM", "consignment_no": "SG1234567890"}
        ]
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "I never received my order")
        
        assert result.outcome == "route_to_backend_cs"
        assert "lost" in result.answer.lower()
        assert "guarantee" in result.answer.lower()

    def test_layer2_courier_return_to_sender(self, mocker):
        """Layer 2: Courier returned order to sender."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = [
            {"delivery_status": "RTS", "consignment_no": "SG1234567890"}
        ]
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "I never received my order")
        
        assert result.outcome == "route_to_backend_cs"
        assert "returned" in result.answer.lower()

    def test_layer2_courier_exception(self, mocker):
        """Layer 2: Courier delivery exception."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = [
            {"delivery_status": "EXCEPTION", "consignment_no": "SG1234567890"}
        ]
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Delivery failed")
        
        assert result.outcome == "route_to_backend_cs"
        assert "issue" in result.answer.lower()

    def test_layer3_wrong_item_eligible(self, mocker):
        """Layer 3: Wrong item received → eligible."""
        now = datetime.now()
        delivery_ts = (now - timedelta(days=3)).timestamp()
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001"}]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "7-day window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "I received wrong item")
        
        assert result.outcome == "eligible_check_passed"
        assert "WRONG_ITEM" in result.handoff_reason

    def test_layer3_allergy_escalates_management(self, mocker):
        """Layer 3: Allergy complaint → escalate_management."""
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {}
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "7-day window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "I have allergy concern")
        
        assert result.outcome == "escalate_management"
        assert "ALLERGY_ESCALATION" in result.handoff_reason

    def test_layer3_expiry_breach_eligible(self, mocker):
        """Layer 3: Product expiry < policy minimum → eligible."""
        now = datetime.now()
        delivery_date = (now - timedelta(days=1)).date()
        best_before_date = (delivery_date + timedelta(days=10)).isoformat()  # 10 days left
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": int(now.timestamp()) - 86400,  # 1 day ago
            "items": [{
                "sku": "SM-1001",
                "best_before_date": best_before_date,
                "storage_type": "ambient"
            }]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "30-day minimum for ambient", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Product expired")
        
        assert result.outcome == "eligible_check_passed"
        assert "EXPIRY_POLICY" in result.handoff_reason

    def test_layer3_expiry_not_breached_ineligible(self, mocker):
        """Layer 3: Product expiry meets minimum → ineligible."""
        now = datetime.now()
        delivery_date = (now - timedelta(days=1)).date()
        best_before_date = (delivery_date + timedelta(days=60)).isoformat()  # 60 days left
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": int(now.timestamp()) - 86400,
            "items": [{
                "sku": "SM-1001",
                "best_before_date": best_before_date,
                "storage_type": "ambient"
            }]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "30-day minimum for ambient", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Product expiry concern")
        
        assert result.outcome == "reject_with_reason"
        assert "EXPIRY_NOT_BREACHED" in result.handoff_reason

    def test_layer3_perishable_24h_with_photo_eligible(self, mocker):
        """Layer 3: Perishable quality issue within 24h with photo → eligible."""
        now = datetime.now()
        delivery_ts = (now - timedelta(hours=12)).timestamp()  # 12 hours ago
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001", "storage_type": "chilled"}],
            "has_photo_evidence": True
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "24-hour window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Quality issue damaged packaging")
        
        assert result.outcome == "eligible_check_passed"
        assert "PERISHABLE_24H_RULE" in result.handoff_reason

    def test_layer3_perishable_over_24h_ineligible(self, mocker):
        """Layer 3: Perishable quality issue over 24h → ineligible."""
        now = datetime.now()
        delivery_ts = (now - timedelta(hours=48)).timestamp()  # 48 hours ago
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001", "storage_type": "chilled"}]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "24-hour window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Quality issue")
        
        assert result.outcome == "reject_with_reason"
        assert "PERISHABLE_24H_RULE" in result.handoff_reason

    def test_layer3_perishable_no_photo_manual_review(self, mocker):
        """Layer 3: Perishable within 24h but no photo → manual_review."""
        now = datetime.now()
        delivery_ts = (now - timedelta(hours=12)).timestamp()
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001", "storage_type": "chilled"}],
            "has_photo_evidence": False
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "24-hour window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Quality issue")
        
        assert result.outcome == "manual_review_required"
        # Answer mentions photo evidence is required
        assert "photo evidence" in result.answer

    def test_layer3_ambient_within_7days_eligible(self, mocker):
        """Layer 3: Ambient return within 7 days → eligible."""
        now = datetime.now()
        delivery_ts = (now - timedelta(days=5)).timestamp()  # 5 days ago
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001", "storage_type": "ambient"}]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "7-day window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Changed my mind")
        
        assert result.outcome == "eligible_check_passed"
        assert "AMBIENT_7D_UNOPENED" in result.handoff_reason

    def test_layer3_ambient_over_7days_ineligible(self, mocker):
        """Layer 3: Ambient return over 7 days → ineligible."""
        now = datetime.now()
        delivery_ts = (now - timedelta(days=10)).timestamp()  # 10 days ago
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.return_value = {
            "id": 1001,
            "delivery_timestamp": delivery_ts,
            "items": [{"sku": "SM-1001", "storage_type": "ambient"}]
        }
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "7-day window", "source": "returns_policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(1001, "Changed my mind")
        
        assert result.outcome == "reject_with_reason"
        assert "AMBIENT_7D_UNOPENED" in result.handoff_reason

    def test_complaint_classification_allergy(self):
        """Complaint classification: allergy keywords."""
        tools = EnquiryTools()
        assert tools._classify_complaint("I have an allergy") == "allergy_complaint"
        assert tools._classify_complaint("allergic to nuts") == "allergy_complaint"

    def test_complaint_classification_wrong_item(self):
        """Complaint classification: wrong item keywords."""
        tools = EnquiryTools()
        assert tools._classify_complaint("Wrong item delivered") == "wrong_item"
        assert tools._classify_complaint("Received incorrect product") == "wrong_item"

    def test_complaint_classification_expiry(self):
        """Complaint classification: expiry keywords."""
        tools = EnquiryTools()
        assert tools._classify_complaint("Product is expired") == "expiry_issue"
        assert tools._classify_complaint("Best before date passed") == "expiry_issue"

    def test_complaint_classification_quality_perishable(self):
        """Complaint classification: perishable quality keywords."""
        tools = EnquiryTools()
        assert tools._classify_complaint("Food is damaged") == "quality_issue_perishable"
        assert tools._classify_complaint("Cold chain broken") == "quality_issue_perishable"

    def test_complaint_classification_ambient_return(self):
        """Complaint classification: ambient return keywords."""
        tools = EnquiryTools()
        assert tools._classify_complaint("Changed my mind") == "ambient_return"
        assert tools._classify_complaint("Want to return unopened item") == "ambient_return"

    def test_error_handling_missing_order(self, mocker):
        """Error handling: order not found."""
        from shiokmart.data import SourceError
        
        mock_repo = mocker.Mock(spec=CommerceRepository)
        mock_repo.refunds.return_value = []
        mock_repo.order.side_effect = SourceError("Order not found")
        
        mock_sources = mocker.Mock(spec=LocalSources)
        mock_sources.courier.return_value = []
        mock_sources.policy.return_value = {"text": "policy", "source": "policy.txt"}
        
        tools = EnquiryTools(mock_repo, mock_sources)
        result = tools.refund_eligibility_check(9999, "Can I get a refund?")
        
        assert result.outcome == "error"
        assert "Unable to check" in result.answer
