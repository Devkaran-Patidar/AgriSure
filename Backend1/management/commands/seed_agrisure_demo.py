from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from Accounts.models import CompanyProfile, FarmerProfile, User
from communications.models import Message, Notification
from contracts.models import Contract
from farmer.models import Crop
from monitoring.models import CropUpdate, Inspection
from negotiations.models import NegotiationOffer
from payments.models import EscrowAccount, FundingTransaction, Milestone


class Command(BaseCommand):
    help = "Create 10 staged demo users and a complete contract workflow."

    password = "DemoPass123!"

    @transaction.atomic
    def handle(self, *args, **options):
        farmers = [
            ("Asha", "Verma", "asha.stage@agrisure.test", "Green Valley Farm", "PENDING"),
            ("Ravi", "Kumar", "ravi.stage@agrisure.test", "Kisan Fields", "VERIFIED"),
            ("Meena", "Patel", "meena.stage@agrisure.test", "Sunrise Organics", "VERIFIED"),
            ("Imran", "Khan", "imran.stage@agrisure.test", "Harvest House", "PENDING"),
            ("Pooja", "Singh", "pooja.stage@agrisure.test", "Riverbend Farm", "VERIFIED"),
        ]
        buyers = [
            ("HarvestLink Foods", "harvestlink.stage@agrisure.test", "PENDING"),
            ("FreshRoute Markets", "freshroute.stage@agrisure.test", "VERIFIED"),
            ("GreenBasket Retail", "greenbasket.stage@agrisure.test", "VERIFIED"),
            ("AgroTrade Processors", "agrotrade.stage@agrisure.test", "PENDING"),
            ("National Grain Co.", "nationalgrain.stage@agrisure.test", "VERIFIED"),
        ]

        farmer_profiles = [
            self.farmer(first, last, email, farm, verification, index)
            for index, (first, last, email, farm, verification) in enumerate(farmers, start=1)
        ]
        buyer_profiles = [
            self.buyer(name, email, verification)
            for name, email, verification in buyers
        ]

        stages = [
            ("Draft contract", "DRAFT", "PLANTED", 10, "UNFUNDED"),
            ("Price negotiation", "NEGOTIATING", "GROWING", 25, "UNFUNDED"),
            ("Contract agreement", "AGREED", "FLOWERING", 55, "FUNDED"),
            ("Crop in progress", "ACTIVE", "FLOWERING", 75, "PARTIALLY_RELEASED"),
            ("Completed delivery", "COMPLETED", "HARVESTED", 100, "RELEASED"),
        ]
        crop_specs = [
            ("Tomato", "Arka Rakshak", "Tomato contract awaiting buyer review"),
            ("Onion", "N-53", "Negotiation in progress"),
            ("Wheat", "HD-2967", "Agreed contract awaiting activation"),
            ("Potato", "Kufri Jyoti", "Growing crop with field updates"),
            ("Turmeric", "Salem", "Harvest delivered and contract completed"),
        ]

        for index, (crop_name, variety, description) in enumerate(crop_specs):
            task, status, stage, progress, escrow_status = stages[index]
            farmer_profile = farmer_profiles[index]
            buyer_profile = buyer_profiles[index]

            crop = Crop.objects.filter(farmer=farmer_profile, name=crop_name, variety=variety).first()
            if crop is None:
                crop = Crop.objects.create(
                    farmer=farmer_profile,
                    name=crop_name,
                    variety=variety,
                    cultivation_area=Decimal("12.50"),
                    expected_quantity=Decimal("100") + index * Decimal("20"),
                    minimum_contract_quantity=Decimal("30"),
                    expected_price=Decimal("25") + index * Decimal("5"),
                    farming_method="Organic" if index % 2 else "Conventional",
                    quality_grade="Premium" if index == 4 else "Grade A",
                    irrigation_type="Drip Irrigation",
                    sowing_date=date(2026, 1, 1) + timedelta(days=index * 10),
                    expected_harvest_date=date(2026, 5, 1) + timedelta(days=index * 12),
                    delivery_location="Pune Collection Centre",
                    description=description,
                )
            else:
                crop.expected_quantity = Decimal("100") + index * Decimal("20")
                crop.minimum_contract_quantity = Decimal("30")
                crop.expected_price = Decimal("25") + index * Decimal("5")
                crop.delivery_location = "Pune Collection Centre"
                crop.description = description
                crop.save()

            now = timezone.now()
            contract_defaults = {
                "farmer": farmer_profile,
                "company": buyer_profile,
                "agreed_quantity": crop.expected_quantity,
                "agreed_price": crop.expected_price,
                "delivery_location": crop.delivery_location,
                "payment_terms": "20% advance and balance at delivery",
                "terms_conditions": "Quality inspection and crop delivery as agreed.",
                "status": status,
            }
            if status in ("AGREED", "ACTIVE", "COMPLETED"):
                contract_defaults["farmer_approved_at"] = now
                contract_defaults["company_approved_at"] = now
                contract_defaults["price_agreed_at"] = now
            if status in ("ACTIVE", "COMPLETED"):
                contract_defaults["farmer_signed_at"] = now
                contract_defaults["company_signed_at"] = now
                contract_defaults["delivery_at"] = now
            if status == "COMPLETED":
                contract_defaults["delivery_confirmed_at"] = now

            contract, _ = Contract.objects.update_or_create(crop=crop, defaults=contract_defaults)
            self.create_contract_support(contract, buyer_profile, farmer_profile, crop, task, status, stage, progress, escrow_status)

        self.stdout.write(self.style.SUCCESS("Created 10 staged demo users and 5 contract records."))
        self.stdout.write("Password for every demo user: DemoPass123!")
        self.stdout.write("Farmers: " + ", ".join(email for _, _, email, _, _ in farmers))
        self.stdout.write("Buyers: " + ", ".join(email for _, email, _ in buyers))

    def farmer(self, first_name, last_name, email, farm_name, verification, index):
        user, _ = User.objects.get_or_create(email=email, defaults={"username": email})
        user.username = email
        user.first_name = first_name
        user.last_name = last_name
        user.role = "FARMER"
        user.is_active = True
        user.is_verified = verification == "VERIFIED"
        user.set_password(self.password)
        user.save()

        profile, _ = FarmerProfile.objects.get_or_create(
            user=user,
            defaults={
                "farm_name": farm_name,
                "address": f"{farm_name}, Pune, Maharashtra",
                "state": "Maharashtra",
                "district": "Pune",
                "land_size_acres": Decimal("12.50") + index,
                "khasra_number": f"STAGE-{index}",
            },
        )
        profile.farm_name = farm_name
        profile.address = f"{farm_name}, Pune, Maharashtra"
        profile.state = "Maharashtra"
        profile.district = "Pune"
        profile.land_size_acres = Decimal("12.50") + index
        profile.khasra_number = f"STAGE-{index}"
        profile.verification_status = verification
        profile.save()
        return profile

    def buyer(self, company_name, email, verification):
        user, _ = User.objects.get_or_create(email=email, defaults={"username": email})
        user.username = email
        user.first_name = company_name
        user.role = "COMPANY"
        user.is_active = True
        user.is_verified = verification == "VERIFIED"
        user.set_password(self.password)
        user.save()

        profile, _ = CompanyProfile.objects.get_or_create(
            user=user,
            defaults={
                "company_name": company_name,
                "business_type": "FOOD_PROCESSOR",
                "contact_person": f"{company_name} Representative",
                "company_address": "Pune, Maharashtra",
                "gst_number": "27AAAAA0000A1Z5",
            },
        )
        profile.company_name = company_name
        profile.business_type = "FOOD_PROCESSOR"
        profile.contact_person = f"{company_name} Representative"
        profile.company_address = "Pune, Maharashtra"
        profile.verification_status = verification
        profile.save()
        return profile

    def create_contract_support(self, contract, buyer, farmer, crop, task, status, stage, progress, escrow_status):
        total = (contract.agreed_price or crop.expected_price) * contract.agreed_quantity
        account, _ = EscrowAccount.objects.update_or_create(
            contract=contract,
            defaults={"total_amount": total, "status": escrow_status},
        )

        milestone_status = "PENDING"
        if escrow_status == "PARTIALLY_RELEASED":
            milestone_status = "FUNDED"
        elif escrow_status == "RELEASED":
            milestone_status = "RELEASED"
        Milestone.objects.update_or_create(
            contract=contract,
            sequence=1,
            defaults={
                "name": "Delivery payment",
                "amount": total,
                "due_date": crop.expected_harvest_date,
                "status": milestone_status,
                "released_at": timezone.now() if milestone_status == "RELEASED" else None,
            },
        )

        CropUpdate.objects.update_or_create(
            crop=crop,
            contract=contract,
            defaults={
                "stage": stage,
                "completion_percent": progress,
                "notes": f"{task}: latest field update for {crop.name}.",
            },
        )

        inspection_status = "REQUESTED"
        if status == "ACTIVE":
            inspection_status = "SCHEDULED"
        elif status == "COMPLETED":
            inspection_status = "COMPLETED"
        Inspection.objects.update_or_create(
            contract=contract,
            defaults={
                "scheduled_for": timezone.now() + timedelta(days=3),
                "status": inspection_status,
                "quality_grade": "Premium" if status == "COMPLETED" else "",
                "certificate_reference": f"QC-{contract.id}-2026" if status == "COMPLETED" else "",
                "notes": f"{task} workflow inspection",
            },
        )

        if status == "NEGOTIATING":
            NegotiationOffer.objects.update_or_create(
                contract=contract,
                offered_by=buyer.user,
                defaults={"offered_price": contract.agreed_price or crop.expected_price, "status": "PENDING"},
            )
        elif status in ("AGREED", "ACTIVE", "COMPLETED"):
            NegotiationOffer.objects.update_or_create(
                contract=contract,
                offered_by=buyer.user,
                defaults={"offered_price": contract.agreed_price or crop.expected_price, "status": "ACCEPTED"},
            )

        if escrow_status in ("FUNDED", "PARTIALLY_RELEASED", "RELEASED"):
            FundingTransaction.objects.get_or_create(
                account=account,
                transaction_type="FUNDING",
                defaults={"amount": total, "status": "COMPLETED", "reference": f"DEMO-FUND-{contract.id}"},
            )
        if escrow_status == "RELEASED":
            FundingTransaction.objects.get_or_create(
                account=account,
                transaction_type="RELEASE",
                defaults={"amount": total, "status": "COMPLETED", "reference": f"DEMO-PAYOUT-{contract.id}"},
            )

        Notification.objects.update_or_create(
            user=buyer.user,
            title=f"{task}: Contract #{contract.id}",
            defaults={
                "message": f"The {crop.name} contract is at the {status} stage.",
                "notification_type": "CONTRACT",
                "is_read": status == "COMPLETED",
            },
        )
        Notification.objects.update_or_create(
            user=farmer.user,
            title=f"{task}: Contract #{contract.id}",
            defaults={
                "message": f"Your {crop.name} crop has a {status} contract.",
                "notification_type": "CONTRACT",
                "is_read": status == "COMPLETED",
            },
        )
        Message.objects.update_or_create(
            sender=buyer.user,
            recipient=farmer.user,
            subject=f"{task} - {crop.name}",
            defaults={
                "contract": contract,
                "body": f"Please complete the next action for Contract #{contract.id}: {task}.",
            },
        )
