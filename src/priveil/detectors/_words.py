"""Built-in word lists shared by the detectors and the replacer (owner: core).

All lists are hand-curated and ship with the package; nothing is downloaded.
"""

from __future__ import annotations

MONTHS: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

WEEKDAYS: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

#: Capitalized words that are never treated as a first name, and never as a
#: surname when extending a name match. Lower-case keys.
#:
#: This is the "common-word exclusion list": months, weekdays, words that are
#: also names (Will, May, Grace, Hope, Bill, Mark, ...), virtue and season
#: names that mostly appear as ordinary words, place names, tech/product terms
#: and the vocabulary of support tickets, chat and email.
COMMON_WORDS: frozenset[str] = frozenset(
    w.lower()
    for w in (
        *MONTHS,
        *WEEKDAYS,
        *["Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec", "Mon", "Tue", "Tues", "Wed", "Thu", "Thur", "Thurs", "Fri", "Sat", "Sun", "Will", "May", "Grace", "Hope", "Bill", "Mark", "Faith", "Joy", "Charity", "Patience", "Prudence", "Mercy", "Constance", "Harmony", "Melody", "Trinity", "Destiny", "Blessing", "Comfort", "Peace", "Purity", "Innocent", "Precious", "Love", "Lucky", "Fancy", "Chance", "Justice", "Liberty", "Honor", "Honour", "Verity", "Unity", "Bliss", "Sunny", "Happy", "Summer", "Autumn", "Winter", "Spring", "Dawn", "Sky", "Storm", "River", "Stone", "Rain", "Snow", "Frost", "Star", "Sun", "Moon", "Ruby", "Amber", "Crystal", "Diamond", "Pearl", "Jade", "Ivy", "Iris", "Hazel", "Olive", "Violet", "Lavender", "Rosemary", "Willow", "Sage", "Basil", "Ginger", "Honey", "Candy", "Sugar", "Pepper", "Cookie", "Rose", "Lily", "Daisy", "Poppy", "Holly", "Chase", "Grant", "Frank", "Guy", "Drew", "Lance", "Rich", "Young", "Long", "Short", "Brown", "Green", "Gray", "Grey", "White", "Black", "Red", "Blue", "Golden", "Silver", "Gold", "Sterling", "Royal", "Noble", "Major", "King", "Queen", "Prince", "Princess", "Duke", "Earl", "Baron", "Pastor", "Bishop", "Saint", "Deacon", "Junior", "Senior", "Kaiser", "Viking", "Hunter", "Archer", "Ace", "Champ", "Boss", "Chef", "Baby", "Babe", "Doll", "Dolly", "Toy", "Tiny", "Teddy", "Angel", "Valentine", "Noel", "Carol", "Merry", "Jolly", "Max", "Edit", "Floor", "Forum", "Man", "Mad", "Sad", "Said", "Owe", "Loot", "Raid", "Kick", "Gun", "Lot", "Per", "Else", "Ante", "My", "Om", "Lo", "Mar", "Mare", "Till", "Harm", "Rut", "Job", "Bo", "Dev", "Tor", "Meta", "Nova", "Luna", "Aurora", "Phoenix", "Apollo", "Atlas", "Echo", "Delta", "Alpha", "Beta", "Gamma", "Sigma", "Omega", "Sierra", "Corona", "Saga", "Rune", "Urban", "Marine", "Coral", "Ebony", "Cord", "Grit", "Harsh", "Sole", "Sol", "Pier", "Gala", "Austin", "Dallas", "Houston", "Denver", "Sydney", "Paris", "London", "Brooklyn", "Georgia", "Carolina", "Florida", "Virginia", "Dakota", "China", "India", "Kenya", "Jordan", "Israel", "Victoria", "Chelsea", "Lincoln", "Washington", "Jackson", "Madison", "Cleveland", "Orlando", "Florence", "Vienna", "Hi", "Hello", "Hey", "Dear", "Thanks", "Thank", "Cheers", "Regards", "Best", "Sincerely", "Please", "Sorry", "Welcome", "Congrats", "Congratulations", "Greetings", "Morning", "Afternoon", "Evening", "Night", "Today", "Tomorrow", "Yesterday", "Tonight", "Week", "Weekend", "Month", "Year", "Quarter", "Yes", "No", "Ok", "Okay", "Sure", "Great", "Good", "Nice", "Cool", "Fine", "Awesome", "Perfect", "Thx", "Ty", "I", "Me", "We", "Us", "You", "Your", "Yours", "They", "Them", "Their", "He", "Him", "His", "She", "Her", "Hers", "It", "Its", "Our", "Ours", "Who", "Whom", "Whose", "What", "When", "Where", "Why", "How", "Which", "The", "A", "An", "This", "That", "These", "Those", "There", "Here", "Some", "Any", "All", "Each", "Every", "Both", "Either", "Neither", "Another", "Other", "Such", "Same", "Also", "Just", "Only", "Even", "Still", "Again", "And", "Or", "But", "Nor", "So", "Yet", "For", "To", "From", "With", "Without", "By", "At", "In", "On", "Of", "Off", "Into", "Onto", "Over", "Under", "About", "Above", "Below", "After", "Before", "Between", "Through", "During", "Until", "Since", "Via", "Per", "Re", "Fwd", "Fw", "Cc", "Bcc", "Subject", "Date", "Sent", "Attached", "Attachment", "Is", "Are", "Was", "Were", "Be", "Been", "Being", "Am", "Do", "Does", "Did", "Done", "Have", "Has", "Had", "Can", "Could", "Would", "Should", "Shall", "Must", "Might", "Let", "Lets", "Get", "Got", "Go", "Going", "Gone", "See", "Seen", "New", "Old", "Next", "Last", "First", "Second", "Third", "Final", "Early", "Late", "Soon", "Now", "Then", "Urgent", "Priority", "High", "Low", "Medium", "Critical", "Open", "Closed", "Pending", "Resolved", "Escalated", "Escalation", "Reopened", "Assigned", "Unassigned", "Waiting", "Blocked", "Done", "Team", "Support", "Customer", "Customers", "Client", "Clients", "User", "Users", "Admin", "Admins", "Owner", "Manager", "Director", "Engineer", "Engineering", "Lead", "Head", "Chief", "Officer", "Agent", "Rep", "Representative", "Member", "Partner", "Vendor", "Supplier", "Contractor", "Intern", "Analyst", "Developer", "Designer", "Product", "Project", "Program", "Platform", "Service", "Services", "Server", "Servers", "Cloud", "Data", "Database", "Login", "Logout", "Password", "Email", "Emails", "Phone", "Address", "Credit", "Card", "Number", "Code", "Key", "Token", "Secret", "Access", "Permission", "Permissions", "Role", "Group", "Domain", "Network", "Office", "Remote", "Hybrid", "Order", "Orders", "Invoice", "Invoices", "Account", "Accounts", "Billing", "Refund", "Refunds", "Payment", "Payments", "Shipping", "Shipment", "Delivery", "Return", "Returns", "Exchange", "Warranty", "Repair", "Replacement", "Cancel", "Cancellation", "Subscription", "Plan", "Plans", "Trial", "Demo", "Release", "Version", "Patch", "Hotfix", "Build", "Deploy", "Deployment", "Test", "Testing", "Staging", "Production", "Prod", "Ops", "Security", "Privacy", "Legal", "Finance", "Marketing", "Sales", "Operations", "Research", "Design", "Quality", "Compliance", "Audit", "Status", "Update", "Updates", "Issue", "Issues", "Bug", "Bugs", "Error", "Errors", "Incident", "Outage", "Ticket", "Tickets", "Case", "Cases", "Request", "Requests", "Note", "Notes", "Action", "Actions", "Question", "Questions", "Answer", "Feedback", "Report", "Reports", "Summary", "Agenda", "Meeting", "Call", "Calls", "Chat", "Message", "Messages", "Channel", "Thread", "Reply", "Replies", "Hold", "Welcome", "Onboarding", "Offboarding", "Renewal", "Contract", "Contracts", "Quote", "Quotes", "Free", "Basic", "Premium", "Standard", "Enterprise", "Business", "Personal", "Pro", "Plus", "Mini", "Ultra", "Lite", "Main", "Core", "Base", "Prime", "Global", "Local", "Internal", "External", "Public", "Private", "Inc", "Corp", "Corporation", "Ltd", "Llc", "Co", "Company", "Group", "Holdings", "Labs", "Systems", "Solutions", "Technologies", "Tech", "Industries", "International", "Mr", "Mrs", "Ms", "Mx", "Dr", "Prof", "Sir", "Madam", "Miss", "API", "SDK", "URL", "IP", "SSN", "CSV", "PDF", "JSON", "HTML", "HTTP", "HTTPS", "SQL", "AWS", "GCP", "VPN", "SSO", "Python", "Java", "Rust", "Swift", "Kotlin", "Scala", "Perl", "Ruby", "Go", "Node", "React", "Docker", "Linux", "Windows", "Mac", "Apple", "Google", "Microsoft", "Amazon", "Slack", "Zoom", "Github", "Gitlab", "Jira"],
    )
)

#: Common words that are also frequent surnames. They never start a name, but
#: may follow a detected first name ("Dana Brown", "Sam King").
SURNAME_WORDS: frozenset[str] = frozenset(
    w.lower()
    for w in ["Brown", "Green", "Gray", "Grey", "White", "Black", "Young", "Long", "Short", "Rich", "King", "Prince", "Hunter", "Archer", "Frank", "Grant", "Chase", "Drew", "Lance", "Golden", "Silver", "Sterling", "Noble", "Royal", "Major", "Duke", "Earl", "Baron", "Bishop", "Saint", "Stone", "River", "Storm", "Snow", "Frost", "Moon", "Star", "Love", "Hope", "Mark", "May", "Will", "Rose", "Holly", "Ivy", "Sage", "Pearl", "Jackson", "Washington", "Lincoln", "Madison", "Cleveland", "Jordan", "Austin", "Houston", "Dallas", "Denver", "Paris", "London", "Chelsea", "Florence", "Victoria", "Joy", "Faith", "Grace", "Bliss", "Summer", "Winter", "Rain", "Cash", "Price", "Hall", "Bell", "Wood", "Mason", "Parker", "Carter", "Cooper", "Baker", "Turner", "Walker", "Reed", "Ford", "Hill", "Lee"]
)

#: Email local parts / handle tokens that name a role, not a person.
ROLE_WORDS: frozenset[str] = frozenset(
    ["support", "info", "admin", "administrator", "noreply", "no", "reply", "donotreply", "do", "not", "sales", "billing", "help", "helpdesk", "team", "contact", "contacts", "hello", "hi", "office", "hr", "it", "ops", "dev", "devops", "security", "abuse", "postmaster", "webmaster", "hostmaster", "marketing", "account", "accounts", "finance", "legal", "press", "media", "jobs", "careers", "service", "services", "notification", "notifications", "alert", "alerts", "mailer", "daemon", "bot", "bots", "system", "root", "user", "users", "test", "tester", "customer", "customers", "order", "orders", "feedback", "care", "staff", "engineering", "eng", "product", "payments", "payment", "invoice", "invoices", "accounting", "receivables", "payables", "procurement", "purchasing", "partners", "partner", "hiring", "recruiting", "talent", "ceo", "cfo", "cto", "coo", "founders", "founder", "general", "all", "everyone", "here", "channel", "news", "newsletter", "updates", "update", "status", "ci", "cd", "build", "builds", "deploy", "release", "releases", "oncall", "on", "call", "incident", "incidents", "escalations", "escalation", "tickets", "ticket", "desk", "servicedesk", "inbox", "mail", "email", "web", "www", "app", "api", "data", "analytics", "growth", "community", "events", "social", "privacy", "compliance", "gdpr", "dpo", "trust", "safety", "qa"]
)

#: Handles that are Slack keywords, not people.
NON_PERSON_HANDLES: frozenset[str] = frozenset({"here", "channel", "everyone", "all"})

#: Webmail providers: their domains do not name the sender's organization.
WEBMAIL_LABELS: frozenset[str] = frozenset(
    ["gmail", "googlemail", "yahoo", "ymail", "rocketmail", "outlook", "hotmail", "live", "msn", "icloud", "me", "mac", "aol", "proton", "protonmail", "pm", "tutanota", "tuta", "gmx", "web", "mail", "email", "yandex", "zoho", "fastmail", "hey", "hushmail", "mailbox", "posteo", "inbox", "qq", "163", "126", "naver", "daum", "rediffmail", "comcast", "verizon", "att", "sbcglobal", "bellsouth", "btinternet", "orange", "free", "laposte", "libero", "virgilio", "wanadoo"]
)

#: Second-level labels that are part of a public suffix (``co.uk``, ``com.au``).
PUBLIC_SECOND_LEVEL: frozenset[str] = frozenset(
    {"co", "com", "org", "net", "ac", "gov", "edu", "ltd", "plc", "ne", "or"}
)

#: Domain labels that never name an organization.
NON_ORG_LABELS: frozenset[str] = frozenset(
    {"example", "test", "localhost", "invalid", "local", "internal", "corp", "lan"}
)

#: Corporate suffixes kept verbatim when an organization name is replaced.
CORP_SUFFIXES: frozenset[str] = frozenset(
    {"inc", "llc", "ltd", "corp", "co", "gmbh", "plc", "ag", "sa", "bv", "pty", "lp", "llp"}
)
