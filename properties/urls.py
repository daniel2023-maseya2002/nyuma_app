"""
URL routing for the properties app.

Strategy:
    /api/properties/landing/     -> LandingView (home hero data)
    /api/properties/facets/      -> FacetCountsView (filter chip counts)
    /api/properties/             -> PublicPropertyViewSet (list)
    /api/properties/{id}/        -> PublicPropertyViewSet (detail)
    /api/properties/my/          -> OwnerPropertyViewSet (owner CRUD)
    /api/properties/admin/       -> AdminPropertyViewSet (admin moderation)

Design note
-----------
DefaultRouter emits an api-root index view at ^$ for EVERY router it creates.
Stacking multiple DefaultRouters under the same URL prefix causes requests
to /api/properties/ to match the FIRST router's api-root index instead of
the actual public listing.

SimpleRouter does NOT emit the api-root index, so we use it for the
management routers. Only the public router needs DefaultRouter (or plain
SimpleRouter — either works once the root is claimed by the public
viewset).
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from .views import (
    AdminPropertyViewSet,
    FacetCountsView,
    LandingView,
    OwnerPropertyViewSet,
    PublicPropertyViewSet,
)


# --- Public router (root) ------------------------------------------------
# Registered at r'' so the list route lands on /api/properties/ and the
# detail route on /api/properties/<pk>/.
public_router = DefaultRouter()
public_router.register(r'', PublicPropertyViewSet, basename='property')


# --- Management router (SimpleRouter — no api-root ^$) -------------------
management_router = SimpleRouter()
management_router.register(r'my', OwnerPropertyViewSet, basename='owner-property')
management_router.register(r'admin', AdminPropertyViewSet, basename='admin-property')


urlpatterns = [
    # Step 10 — landing + facets.
    # MUST come before the routers, because `public_router` would otherwise
    # interpret "landing" and "facets" as a <pk> path segment and try to look
    # up a Property with pk="landing" / "facets".
    path('landing/', LandingView.as_view(), name='property-landing'),
    path('facets/', FacetCountsView.as_view(), name='property-facets'),

    # Management first (more specific prefixes: ^my/ and ^admin/).
    path('', include(management_router.urls)),
    # Public last: only ^$, ^<pk>/, and the .json suffix routes.
    path('', include(public_router.urls)),
]