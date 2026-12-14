"""Shared page wording for the Streamlit and static versions."""

CHAIN = [
    ("iron-ore", "Iron ore"), ("coal", "Steelmaking coal"),
    ("china", "China imports"), ("routes", "Shipping routes"),
    ("tonnage-watch", "Tonnage watch"),
]
FOOTER = (
    "Source: IMF PortWatch, UN Global Platform. Estimated volumes from ship "
    "tracking; these run roughly 10-15% below official port figures, so use them "
    "for direction and timing rather than exact tonnages."
)
IRON_DEK = "Pilbara and Brazil · Million tonnes per week · Four-week averages"
IRON_CAPTION = (
    "Capesize supply side. Pilbara ore reaches China in about two "
    "weeks; Brazilian ore travels roughly three times as far, so cargo shifting "
    "from Australia to Brazil keeps Capes employed for longer."
)
CHINA_CAPTION = (
    "Where the voyages end. Arrivals lagging behind exports "
    "usually mean more ships still at sea or waiting to discharge, keeping "
    "tonnage tied up. PortWatch overstates recent falls: in October 2026 it shows "
    "imports down about 9% on a year earlier, while China customs data shows iron "
    "ore down 5.1% and coal down 5.5%. Read it for direction, not exact size."
)
COAL_CAPTION = (
    "Mainly Panamax and Cape cargoes out of Queensland. Read "
    "it alongside iron ore: steelmakers buying both inputs points to healthier "
    "demand across sizes."
)
ROUTE_DEFINITION = (
    "Dry bulk carriers passing each route per week, all sizes (Handysize to Capesize), "
    "laden and in ballast. Containerships, tankers and other vessels are excluded. "
    "Capesizes cannot fit through Panama."
)
ROUTES_CAPTION = (
    f"{ROUTE_DEFINITION} Fewer Panama transits push "
    "Panamax and Supramax cargoes onto longer routes, which absorbs fleet "
    "capacity and tends to support rates."
)
