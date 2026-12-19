"""General public pages.

  home          /                   homepage: shorts, then long stories + filters
  buy_credits   /nunua-credits/     choose credits, pay by M-Pesa, send a request
  stories_list  /simulizi-ndefu/    all long stories with search
"""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import redirect, render

from accounts.credits import (
    CREDIT_PRICE_TZS,
    MAX_CREDITS_PER_REQUEST,
    PAYMENT_NUMBER,
    CreditError,
    create_request,
)

from shorts.models import ShortStory
from stories.models import Story, StoryCategory, StoryReaction


def _published_stories():


    """Published stories with like and chapter counts attached."""
    return (
        Story.objects.filter(is_published=True)
        .select_related("category", "author")
        .annotate(
            likes_count=Count(
                "reactions", filter=Q(reactions__value=StoryReaction.LIKE)
            ),
            chapter_count=Count("chapters", distinct=True),
        )
    )


GENRE_SLUGS = {"mapenzi", "drama", "kusisimua", "mzimu", "kampasi"}


def home(request):


    """Homepage. `?filter=` picks the order or genre:


    mpya (newest), maarufu (most viewed) or a genre in GENRE_SLUGS.


    """
    current_filter = request.GET.get("filter", "mpya").strip()

    stories = _published_stories()

    if current_filter == "maarufu":
        stories = stories.order_by("-views")
    elif current_filter in GENRE_SLUGS:
        stories = stories.filter(category__slug=current_filter).order_by("-created_at")
    else:
        current_filter = "mpya"
        stories = stories.order_by("-created_at")

    featured = (
        _published_stories()
        .filter(is_featured=True)
        .order_by("-created_at")
        .first()
    )

    paginator = Paginator(stories, 30)
    page_obj = paginator.get_page(request.GET.get("page"))

    latest_shorts = ShortStory.objects.filter(published=True).order_by("-created_at")[:12]

    return render(
        request,
        "pages/home.html",
        {
            "featured": featured,
            "stories": page_obj,
            "current_filter": current_filter,
            "latest_shorts": latest_shorts,
        },
    )


def buy_credits(request):
    """/nunua-credits/: pick credits, pay by M-Pesa, then send a CreditRequest."""
    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect(f"/login/?next={request.path}")
        try:
            credits = int(request.POST.get("credits", ""))
        except ValueError:
            credits = 0
        try:
            create_request(request.user, credits=credits, reference=request.POST.get("reference"))
        except CreditError as exc:
            messages.error(request, str(exc))
            return redirect("buy_credits")
        messages.success(
            request, "Ombi lako limepokelewa. Utapata arifa credits zikiongezwa."
        )
        return redirect("account_dashboard")

    return render(
        request,
        "payment/buy_credits.html",
        {
            "credit_price": CREDIT_PRICE_TZS,
            "credit_price_display": f"{CREDIT_PRICE_TZS:,}",
            "max_credits": MAX_CREDITS_PER_REQUEST,
            "quick_amounts": (1, 3, 5, 10),
            "payment_number": PAYMENT_NUMBER,
        },
    )


def stories_list(request):


    """All published long stories, with search (?q=) and category filter."""
    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()

    stories = _published_stories().order_by("-updated_at", "-created_at")

    if query:
        stories = stories.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(category__name__icontains=query)
            | Q(author__pen_name__icontains=query)
        ).distinct()

    if category_slug:
        stories = stories.filter(category__slug=category_slug)

    paginator = Paginator(stories, 24)
    page_obj = paginator.get_page(request.GET.get("page"))
    categories = StoryCategory.objects.filter(stories__is_published=True).distinct()

    return render(
        request,
        "pages/stories_list.html",
        {
            "stories": page_obj,
            "page_obj": page_obj,
            "query": query,
            "categories": categories,
            "selected_category_slug": category_slug,
        },
    )
