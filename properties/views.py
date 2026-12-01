"""
API views for the properties app.

Surfaces:
    - PublicPropertyViewSet   : anyone can list/detail visible properties
    - OwnerPropertyViewSet    : authenticated owner CRUD on own properties
    - AdminPropertyViewSet    : admin moderation + all-property listing
    - LandingView             : (Step 10) one-shot home hero data
    - FacetCountsView         : (Step 10) filter chip counts
"""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.permissions import IsAdminRole, IsApprovedOwner

from .filters import PropertyFilter
from .models import Property
from .permissions import IsOwnerOfProperty, IsPropertyOwnerOrAdmin
from .serializers import (
    PropertyCardSerializer,
    PropertyCreateUpdateSerializer,
    PropertyDetailSerializer,
    PropertyImageSerializer,
    PropertyImageUploadSerializer,
    PropertyListSerializer,
    StatusTransitionSerializer,
)


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------

class NyumaPagination(PageNumberPagination):
    """
    Explicit pagination for all Nyuma list endpoints.
    Uses PAGE_SIZE from settings but allows per-request override via ?page_size.
    Capped at 100 to prevent oversized requests.
    """
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------

class PublicPropertyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET /api/properties/         - list visible properties
    GET /api/properties/{id}/    - detail of a visible property

    Anonymous access allowed. Rented/sold/pending/suspended properties are
    excluded — see `get_queryset`.
    """
    permission_classes = [AllowAny]
    serializer_class = PropertyListSerializer
    filterset_class = PropertyFilter
    pagination_class = NyumaPagination
    search_fields = ['title', 'description', 'reference', 'location__city', 'location__neighborhood']
    ordering_fields = ['price', 'published_at', 'created_at', 'bedrooms', 'surface_area']
    ordering = ['-published_at']

    # Friendly ordering shortcuts the frontend can hard-code (Step 10)
    ORDERING_MAP = {
        'recent': '-published_at',
        'oldest': 'published_at',
        'price_asc': 'price',
        'price_desc': '-price',
        'popular': '-view_count',
    }

    def filter_queryset(self, queryset):
        ordering = self.request.query_params.get('ordering')
        if ordering in self.ORDERING_MAP:
            return super().filter_queryset(queryset).order_by(self.ORDERING_MAP[ordering])
        return super().filter_queryset(queryset)

    def get_queryset(self):
        return Property.objects.filter(
            approval_status=Property.ApprovalStatus.APPROVED,
            visibility_status=Property.VisibilityStatus.ACTIVE,
            availability_status=Property.AvailabilityStatus.AVAILABLE,
        ).select_related('owner', 'category', 'location').prefetch_related('images')

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return PropertyDetailSerializer
        return PropertyListSerializer


# ---------------------------------------------------------------------------
# Owner
# ---------------------------------------------------------------------------

class OwnerPropertyViewSet(viewsets.ModelViewSet):
    """
    Owner-scoped CRUD on their own properties.
    """
    permission_classes = [IsAuthenticated, IsApprovedOwner]
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    filterset_class = PropertyFilter
    pagination_class = NyumaPagination
    search_fields = ['title', 'reference', 'location__city']
    ordering_fields = ['created_at', 'price', 'published_at']
    ordering = ['-created_at']

    def get_queryset(self):
        return Property.objects.filter(
            owner=self.request.user,
        ).select_related('owner', 'category', 'location').prefetch_related('images', 'amenities')

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return PropertyCreateUpdateSerializer
        if self.action == 'retrieve':
            return PropertyDetailSerializer
        return PropertyListSerializer

    def perform_create(self, serializer):
        serializer.save(
            owner=self.request.user,
            approval_status=Property.ApprovalStatus.PENDING,
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.archive()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ---- images ----

    @action(
        detail=True,
        methods=['post'],
        url_path='images',
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload_image(self, request, pk=None):
        prop = self.get_object()
        serializer = PropertyImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image = serializer.save(property=prop)
        return Response(
            PropertyImageSerializer(image, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['delete'], url_path=r'images/(?P<image_id>\d+)')
    def delete_image(self, request, pk=None, image_id=None):
        prop = self.get_object()
        try:
            img = prop.images.get(pk=image_id)
        except prop.images.model.DoesNotExist:
            return Response(
                {'detail': 'Image not found on this property.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        img.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ---- availability transitions ----

    @action(detail=True, methods=['post'], url_path='mark-rented')
    def mark_rented(self, request, pk=None):
        prop = self.get_object()
        try:
            prop.mark_rented()
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'], url_path='mark-sold')
    def mark_sold(self, request, pk=None):
        prop = self.get_object()
        try:
            prop.mark_sold()
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'], url_path='mark-available')
    def mark_available(self, request, pk=None):
        prop = self.get_object()
        prop.mark_available()
        return Response(PropertyDetailSerializer(prop).data)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

class AdminPropertyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    Admin moderation surface.
    """
    permission_classes = [IsAdminRole]
    filterset_class = PropertyFilter
    pagination_class = NyumaPagination
    search_fields = ['title', 'reference', 'owner__email', 'location__city']
    ordering_fields = ['created_at', 'price', 'published_at']
    ordering = ['-created_at']

    def get_queryset(self):
        return Property.objects.all().select_related(
            'owner', 'category', 'location'
        ).prefetch_related('images', 'amenities')

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return PropertyDetailSerializer
        return PropertyListSerializer

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        prop = self.get_object()
        prop.approve()
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        serializer = StatusTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get('reason', '')
        if not reason:
            raise ValidationError({'reason': 'A rejection reason is required.'})
        prop = self.get_object()
        prop.reject(reason)
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'])
    def suspend(self, request, pk=None):
        serializer = StatusTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get('reason', '')
        if not reason:
            raise ValidationError({'reason': 'A suspension reason is required.'})
        prop = self.get_object()
        prop.suspend(reason)
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'])
    def reactivate(self, request, pk=None):
        prop = self.get_object()
        prop.reactivate()
        return Response(PropertyDetailSerializer(prop).data)

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        prop = self.get_object()
        prop.archive()
        return Response(PropertyDetailSerializer(prop).data)


# ---------------------------------------------------------------------------
# Step 10 — Landing, facets, modern search
# ---------------------------------------------------------------------------

class LandingView(APIView):
    """
    GET /api/properties/landing/

    Single round-trip for the home page hero:
      - counts by transaction type (for the Rent/Sale toggle badges)
      - top N featured rentals + top N featured sales
      - newly published across both types

    Query params:
      - ?type=RENT|SALE  (optional; echoes back as `highlight`)
      - ?limit=6         (default 6; max 20)
    """

    permission_classes = [AllowAny]

    def get(self, request):
        from django.db.models import Count

        highlight_type = request.query_params.get('type', '').upper()
        try:
            limit = int(request.query_params.get('limit', 6))
        except (TypeError, ValueError):
            limit = 6
        limit = max(1, min(limit, 20))

        base = Property.objects.filter(
            approval_status=Property.ApprovalStatus.APPROVED,
            visibility_status=Property.VisibilityStatus.ACTIVE,
            availability_status=Property.AvailabilityStatus.AVAILABLE,
        ).select_related('owner', 'category', 'location').prefetch_related('images')

        # Counts by transaction type
        counts = dict(
            base.values('transaction_type')
            .annotate(c=Count('id'))
            .values_list('transaction_type', 'c')
        )

        def _pick(txn_type):
            return list(
                base.filter(transaction_type=txn_type).order_by('-published_at')[:limit]
            )

        recent = list(base.order_by('-published_at')[:limit])

        context = {'request': request}
        return Response({
            'counts': {
                'RENT': counts.get('RENT', 0),
                'SALE': counts.get('SALE', 0),
                'total': sum(counts.values()),
            },
            'highlight': highlight_type or None,
            'rentals': PropertyCardSerializer(_pick('RENT'), many=True, context=context).data,
            'sales': PropertyCardSerializer(_pick('SALE'), many=True, context=context).data,
            'recent': PropertyCardSerializer(recent, many=True, context=context).data,
        })


class FacetCountsView(APIView):
    """
    GET /api/properties/facets/

    Returns counts for each filter option so the frontend can render:
      - toggle badges ("Rent 42 / Sale 18")
      - category chips with counts
      - city chips with counts
      - price-bucket chips with counts

    Accepts the same query params as the public list endpoint
    (?city=Goma, ?transaction_type=RENT, etc.) — the facet counts
    reflect the filtered set.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        from django.db.models import Count, Q

        base = Property.objects.filter(
            approval_status=Property.ApprovalStatus.APPROVED,
            visibility_status=Property.VisibilityStatus.ACTIVE,
            availability_status=Property.AvailabilityStatus.AVAILABLE,
        )

        # Apply the same filters the list endpoint honors
        filterset = PropertyFilter(data=request.query_params, queryset=base)
        if filterset.is_valid():
            base = filterset.qs

        # Transaction type
        tt_rows = (
            base.values('transaction_type')
            .annotate(count=Count('id'))
            .order_by('transaction_type')
        )
        tt_labels = dict(Property.TransactionType.choices)
        tt_facet = [
            {
                'value': r['transaction_type'],
                'label': tt_labels.get(r['transaction_type'], r['transaction_type']),
                'count': r['count'],
            }
            for r in tt_rows
        ]
        # Always include both keys (0 if none), RENT first
        present = {f['value'] for f in tt_facet}
        for value, label in Property.TransactionType.choices:
            if value not in present:
                tt_facet.append({'value': value, 'label': label, 'count': 0})
        tt_facet.sort(key=lambda x: (x['value'] != 'RENT', x['value']))

        # Categories
        cat_rows = (
            base.values('category__slug', 'category__name')
            .annotate(count=Count('id'))
            .order_by('-count')
        )
        cat_facet = [
            {
                'value': r['category__slug'],
                'label': r['category__name'],
                'count': r['count'],
            }
            for r in cat_rows
        ]

        # Cities
        city_rows = (
            base.values('location__city')
            .annotate(count=Count('id'))
            .order_by('-count')[:20]
        )
        city_facet = [
            {
                'value': r['location__city'],
                'label': r['location__city'],
                'count': r['count'],
            }
            for r in city_rows
        ]

        # Price buckets
        buckets = [
            ('0-100', 'Under $100', Q(price__lt=100)),
            ('100-500', '$100 - $500', Q(price__gte=100, price__lt=500)),
            ('500-2000', '$500 - $2,000', Q(price__gte=500, price__lt=2000)),
            ('2000-10000', '$2,000 - $10,000', Q(price__gte=2000, price__lt=10000)),
            ('10000+', '$10,000+', Q(price__gte=10000)),
        ]
        price_facet = [
            {'value': v, 'label': lbl, 'count': base.filter(q).count()}
            for v, lbl, q in buckets
        ]

        return Response({
            'transaction_type': tt_facet,
            'category': cat_facet,
            'city': city_facet,
            'price_buckets': price_facet,
        })