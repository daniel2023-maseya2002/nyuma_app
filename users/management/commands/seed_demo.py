"""
Seed the development database with realistic demo data.

Usage:
    python manage.py seed_demo              # add demo data (idempotent)
    python manage.py seed_demo --reset      # wipe non-admin data first
"""

import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import ViewModel, WhatsAppClick
from commissions.models import Commission
from properties.commission_config import CommissionConfig
from properties.commission_snapshot import CommissionSnapshot
from properties.models import Amenity, Category, Location, Property
from transactions.models import RentalTerms, SaleTerms, Transaction
from users.models import User


DEMO_PASSWORD = 'Passw0rd!23'

CITIES = [
    ('Goma', 'Himbi', Decimal('-1.679700'), Decimal('29.222500')),
    ('Goma', 'Katindo', Decimal('-1.666700'), Decimal('29.233300')),
    ('Goma', 'Les Volcans', Decimal('-1.683300'), Decimal('29.216700')),
    ('Bukavu', 'Ibanda', Decimal('-2.510000'), Decimal('28.860000')),
    ('Kinshasa', 'Gombe', Decimal('-4.316700'), Decimal('15.300000')),
    ('Kinshasa', 'Limete', Decimal('-4.350000'), Decimal('15.316700')),
]

CATEGORIES = [
    ('apartment', 'Apartment', 1),
    ('house-villa', 'House / Villa', 2),
    ('land', 'Land', 3),
    ('commercial', 'Commercial Property', 4),
    ('office', 'Office', 5),
    ('shop', 'Shop', 6),
    ('warehouse', 'Warehouse', 7),
    ('other', 'Other', 8),
]

AMENITIES = [
    ('Running Water', 'water-drop'),
    ('Electricity', 'bolt'),
    ('Parking', 'car'),
    ('Furnished', 'sofa'),
    ('Air Conditioning', 'wind'),
    ('24/7 Security', 'shield'),
    ('Swimming Pool', 'water'),
    ('Garden', 'leaf'),
    ('Internet', 'wifi'),
    ('Balcony', 'door-open'),
]

RENTAL_TITLES = [
    'Modern 2BR Apartment in Himbi',
    'Sunny 3BR Villa with Garden',
    'Cozy 1BR Studio near Lake Kivu',
    'Spacious 4BR House with Pool',
    'Affordable 2BR Apartment Katindo',
    'Luxury 3BR Penthouse Les Volcans',
    'Furnished 2BR Apartment Gombe',
    'Quiet 2BR House in Ibanda',
    'Charming 1BR near City Center',
    'Family 4BR Villa with Parking',
    'Compact Studio for Young Professionals',
    'Bright 2BR with Balcony',
]

SALE_TITLES = [
    'Spacious 4BR Villa for Sale',
    'Commercial Lot in Gombe',
    'Land Plot 500m2 in Katindo',
    'Modern 3BR House for Sale',
    'Office Space 120m2 Downtown',
    'Retail Shop on Main Road',
    'Industrial Warehouse near Port',
    'Residential Plot in Himbi',
    'Recently Renovated 3BR House',
    'Prime Commercial Building',
    'Family Home 5BR with Garden',
    'Investment Land 1000m2',
]


class Command(BaseCommand):
    help = 'Seed the database with demo data'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete all non-admin demo data before seeding.',
        )

    def handle(self, *args, **options):
        if options['reset']:
            self._reset()

        self._seed_config()
        cats = self._seed_categories()
        amenities = self._seed_amenities()
        admin = self._seed_admin()
        owners = self._seed_owners()
        properties = self._seed_properties(cats, amenities, owners)
        self._seed_transactions(properties)
        self._seed_analytics(properties)

        self.stdout.write(self.style.SUCCESS('\nDemo data seeded successfully.'))
        self.stdout.write('\nLogins:')
        self.stdout.write(f'  Admin:    admin@nyuma.cd     / {DEMO_PASSWORD}')
        self.stdout.write(f'  Owner 1:  owner1@nyuma.cd    / {DEMO_PASSWORD}  (approved)')
        self.stdout.write(f'  Owner 2:  owner2@nyuma.cd    / {DEMO_PASSWORD}  (pending approval)')
        self.stdout.write(f'  Owner 3:  owner3@nyuma.cd    / {DEMO_PASSWORD}  (suspended)')

    # ---------- reset ----------

    def _reset(self):
        self.stdout.write('Resetting non-admin demo data...')

        # 1. Break the two PROTECT links from Transaction
        Transaction.objects.all().update(
            commission_record=None,
            commission_snapshot=None,
        )

        # 2. Commissions (safe - no Transaction points at them)
        Commission.objects.all().delete()

        # 3. Analytics (CASCADE from Property, but explicit is safer)
        ViewModel.objects.all().delete()
        WhatsAppClick.objects.all().delete()

        # 4. Transactions (RentalTerms / SaleTerms CASCADE)
        Transaction.objects.all().delete()

        # 5. Snapshots (still PROTECT against Property deletion - must go
        #    before Property or you get ProtectedError)
        CommissionSnapshot.objects.all().delete()

        # 6. Properties (no transactions, no snapshots, no commissions remain)
        Property.objects.all().delete()

        # 7. Owners (last - Property.owner and Transaction.owner PROTECT
        #    are resolved by now)
        User.objects.filter(role=User.Role.OWNER).delete()

        self.stdout.write(self.style.WARNING('  Non-admin data wiped.'))

    # ---------- config ----------

    def _seed_config(self):
        CommissionConfig.objects.update_or_create(
            pk=1,
            defaults={
                'commission_reference_months': 1,
                'client_savings_pct': Decimal('20.00'),
                'owner_incentive_pct': Decimal('10.00'),
                'nyuma_revenue_pct': Decimal('70.00'),
                'default_guarantee_months': 4,
                'grace_days': 30,
            },
        )
        self.stdout.write('  Config ready (20/10/70).')

    # ---------- categories + amenities ----------

    def _seed_categories(self):
        cats = {}
        for slug, name, order in CATEGORIES:
            cat, _ = Category.objects.get_or_create(
                slug=slug,
                defaults={'name': name, 'display_order': order},
            )
            cats[slug] = cat
        self.stdout.write(f'  Categories: {len(cats)}')
        return list(cats.values())

    def _seed_amenities(self):
        amens = []
        for name, icon in AMENITIES:
            amenity, _ = Amenity.objects.get_or_create(
                name=name,
                defaults={'icon': icon},
            )
            amens.append(amenity)
        self.stdout.write(f'  Amenities: {len(amens)}')
        return amens

    # ---------- users ----------

    def _seed_admin(self):
        admin, created = User.objects.get_or_create(
            email='admin@nyuma.cd',
            defaults={
                'role': User.Role.ADMIN,
                'approval_status': User.ApprovalStatus.APPROVED,
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            admin.set_password(DEMO_PASSWORD)
            admin.save()
        self.stdout.write(f'  Admin: admin@nyuma.cd')
        return admin

    def _seed_owners(self):
        owners = []

        # Owner 1 - approved
        o1, created = User.objects.get_or_create(
            email='owner1@nyuma.cd',
            defaults={
                'role': User.Role.OWNER,
                'phone': '+243900000001',
                'whatsapp_number': '+243900000001',
                'bio': 'Experienced landlord in Goma.',
            },
        )
        if created:
            o1.set_password(DEMO_PASSWORD)
            o1.save()
            o1.approve()
        owners.append(o1)

        # Owner 2 - pending approval
        o2, created = User.objects.get_or_create(
            email='owner2@nyuma.cd',
            defaults={
                'role': User.Role.OWNER,
                'phone': '+243900000002',
                'whatsapp_number': '+243900000002',
                'bio': 'New owner - awaiting approval.',
            },
        )
        if created:
            o2.set_password(DEMO_PASSWORD)
            o2.save()
        owners.append(o2)

        # Owner 3 - suspended
        o3, created = User.objects.get_or_create(
            email='owner3@nyuma.cd',
            defaults={
                'role': User.Role.OWNER,
                'phone': '+243900000003',
                'whatsapp_number': '+243900000003',
                'bio': 'Suspended for demo purposes.',
            },
        )
        if created:
            o3.set_password(DEMO_PASSWORD)
            o3.save()
            o3.approve()
            o3.suspend('Demo suspension - unpaid commission.')
        owners.append(o3)

        self.stdout.write(f'  Owners: 3 (1 approved, 1 pending, 1 suspended)')
        return owners

    # ---------- properties ----------

    def _seed_properties(self, cats, amenities, owners):
        approved_owner = owners[0]
        properties = []

        for i, title in enumerate(RENTAL_TITLES):
            city, neighborhood, lat, lng = CITIES[i % len(CITIES)]
            prop = self._create_property(
                owner=approved_owner,
                title=title,
                transaction_type=Property.TransactionType.RENT,
                category=random.choice(cats),
                price=Decimal(str(random.choice([150, 200, 300, 400, 500, 700]))),
                city=city,
                neighborhood=neighborhood,
                latitude=lat,
                longitude=lng,
                amenities=random.sample(amenities, k=random.randint(2, 5)),
                rent_fields=True,
            )
            properties.append(prop)

        for i, title in enumerate(SALE_TITLES):
            city, neighborhood, lat, lng = CITIES[i % len(CITIES)]
            prop = self._create_property(
                owner=approved_owner,
                title=title,
                transaction_type=Property.TransactionType.SALE,
                category=random.choice(cats),
                price=Decimal(str(random.choice([15000, 25000, 50000, 80000, 120000, 200000]))),
                city=city,
                neighborhood=neighborhood,
                latitude=lat,
                longitude=lng,
                amenities=random.sample(amenities, k=random.randint(1, 4)),
                rent_fields=False,
            )
            properties.append(prop)

        self.stdout.write(f'  Properties: {len(properties)} (12 rentals, 12 sales)')
        return properties

    def _create_property(
        self, owner, title, transaction_type, category, price,
        city, neighborhood, latitude, longitude, amenities, rent_fields,
    ):
        location = Location.objects.create(
            country='DRC',
            city=city,
            neighborhood=neighborhood,
            latitude=latitude,
            longitude=longitude,
            is_approximate=True,
        )
        kwargs = {
            'owner': owner,
            'title': title,
            'description': f'A great {category.name.lower()} in {neighborhood}, {city}.',
            'category': category,
            'transaction_type': transaction_type,
            'price': price,
            'currency': 'USD',
            'bedrooms': random.choice([1, 2, 3, 4]) if rent_fields else None,
            'bathrooms': random.choice([1, 2, 3]) if rent_fields else None,
            'surface_area': Decimal(str(random.choice([60, 80, 100, 150, 200, 300]))),
            'location': location,
            'has_parking': random.choice([True, False]),
            'has_water': True,
            'has_electricity': True,
            'is_furnished': random.choice([True, False]),
        }
        if rent_fields:
            months = 4
            kwargs.update({
                'standard_guarantee_months': months,
                'standard_guarantee_amount': price * months,
                'nyuma_participates': True,
                'nyuma_reduced_guarantee_amount': price * months - Decimal('80'),
                'first_month_rent_required': True,
                'other_mandatory_fees': Decimal('0.00'),
            })

        prop = Property.objects.create(**kwargs)
        prop.amenities.set(amenities)
        prop.approve()
        return prop

    # ---------- transactions + commissions ----------

    def _seed_transactions(self, properties):
        rentals = [p for p in properties if p.transaction_type == Property.TransactionType.RENT][:3]
        sales = [p for p in properties if p.transaction_type == Property.TransactionType.SALE][:2]

        count = 0
        if rentals:
            self._create_rental_txn(rentals[0], confirm=False, complete=False)
            count += 1
        if len(rentals) > 1:
            self._create_rental_txn(rentals[1], confirm=True, complete=False)
            count += 1
        if len(rentals) > 2:
            self._create_rental_txn(rentals[2], confirm=True, complete=True)
            count += 1
        if sales:
            self._create_sale_txn(sales[0], confirm=True, complete=False)
            count += 1
        if len(sales) > 1:
            txn = self._create_sale_txn(sales[1], confirm=True, complete=True)
            if txn.commission_record:
                txn.commission_record.mark_paid(
                    payment_reference='DEMO-PAID-001',
                    payment_method='Airtel Money',
                )
            count += 1

        self.stdout.write(f'  Transactions: {count}')
        self.stdout.write(f'  Commissions: created by completion')

    def _create_rental_txn(self, prop, confirm, complete):
        txn = Transaction.objects.create(
            property_obj=prop,
            owner=prop.owner,
            transaction_type=Transaction.TransactionType.RENT,
            client_name='Demo Client',
            client_phone='+243911111111',
        )
        RentalTerms.objects.create(
            transaction=txn,
            guarantee_months=4,
            standard_guarantee_amount=prop.price * 4,
            nyuma_participates=True,
            reduced_guarantee_amount=prop.price * 4 - Decimal('80'),
            first_month_rent_required=True,
            other_fees=Decimal('0.00'),
        )
        if confirm:
            txn.confirm()
        if complete:
            txn.complete()
        return txn

    def _create_sale_txn(self, prop, confirm, complete):
        txn = Transaction.objects.create(
            property_obj=prop,
            owner=prop.owner,
            transaction_type=Transaction.TransactionType.SALE,
            client_name='Demo Buyer',
            client_phone='+243922222222',
        )
        SaleTerms.objects.create(
            transaction=txn,
            sale_price=prop.price,
            deposit_amount=prop.price * Decimal('0.10'),
            other_fees=Decimal('0.00'),
        )
        if confirm:
            txn.confirm()
        if complete:
            txn.complete()
        return txn

    # ---------- analytics ----------

    def _seed_analytics(self, properties):
        count_views = 0
        count_clicks = 0
        for prop in properties:
            n_views = random.randint(0, 15)
            for _ in range(n_views):
                ViewModel.objects.create(
                    property=prop,
                    ip_address='41.243.1.' + str(random.randint(1, 254)),
                    user_agent='Mozilla/5.0 Demo',
                )
                count_views += 1
            n_clicks = random.randint(0, 5)
            for _ in range(n_clicks):
                WhatsAppClick.objects.create(
                    property=prop,
                    ip_address='41.243.1.' + str(random.randint(1, 254)),
                    user_agent='Mozilla/5.0 Demo',
                )
                count_clicks += 1

        self.stdout.write(f'  Analytics: {count_views} views, {count_clicks} whatsapp clicks')
