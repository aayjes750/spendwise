// Sorts a purchase into one of the app's spending categories.

export const NOT_SPENDING = 'not_spending'; // payments, transfers, fees, cash

// Checked in order, so specific rules come before broad ones. Card issuers
// don't treat superstores, warehouse clubs or Amazon as grocery stores, so
// those are general spending even if the bank labels them "Groceries".
const RULES = [
  [NOT_SPENDING, /thank you|auto ?pay\b|payment received|payment to |online pa?ymt|online payment|mobile payment|bill ?pay|\be-?payment|card payment|credit crd|directpay|\btransfer\b|\bzelle\b|\bvenmo\b|cash app|\batm\b|withdrawal|cash advance|interest charge|annual (membership )?fee|late fee|foreign transaction fee|direct dep|payroll/],

  ['dining', /uber ?\*? ?eats|doordash|grubhub|postmates|seamless/],
  ['grocery', /amazon ?fresh|amzn ?fresh|instacart/],
  ['streaming', /prime video|amazon music|audible/],
  ['gas', /costco gas|sam'?s ?club (gas|fuel)|walmart (gas|fuel)|kroger fuel|safeway fuel/],
  ['catch_all', /costco|sam'?s ?club|\bbj'?s wholesale|wal-?mart|wm supercenter|\btarget\b|amazon|amzn/],

  ['grocery', /trader joe|whole ?foods|wholefds|kroger|safeway|\baldi\b|publix|wegmans|\bh-?e-?b\b|sprouts|food lion|stop ?& ?shop|hy-?vee|cub foods|lunds|fresh thyme|albertsons|ralphs|giant eagle|winco|harris teeter|market basket|\bfestival foods|supermarket|super market|grocer/],
  ['dining', /^tst ?\*|starbucks|mcdonald|chipotle|dunkin|chick-?fil|panera|subway|taco bell|wendy'?s|burger king|domino'?s|pizza|papa john|five guys|shake shack|sweetgreen|panda express|in-n-out|popeyes|\bkfc\b|noodles|jimmy john|raising cane|caribou|restaurant|ristorante|\bcafe\b|caf[eé]|coffee|\bgrill\b|sushi|ramen|taqueria|\btacos?\b|burger|bistro|bakery|\bdeli\b|diner|steakhouse|\bbbq\b|brewing|brewery|\bpub\b|eatery/],

  ['flights', /delta air|united air|^united \d|american air|southwes|jetblue|alaska air|spirit air|frontier air|sun country|hawaiian air|emirates|etihad|qatar air|flydubai|air canada|air india|lufthansa|british air|air france|\bklm\b|airlines?\b|airways/],
  ['hotels', /marriott|hilton|hyatt|holiday inn|hampton inn|sheraton|westin|courtyard|best western|la quinta|wyndham|airbnb|\bvrbo\b|booking\.com|hotels?\b|motel|\binn\b|resort|hostel/],

  ['gas', /\bshell\b|exxon|\bmobil\b|chevron|texaco|\bbp\b|speedway|marathon petro|sunoco|valero|conoco|phillips 66|circle k|kwik trip|kwik star|holiday station|quiktrip|\bqt \d|\bwawa\b|sheetz|racetrac|\bcitgo\b|gas station|\bfuel\b/],
  ['gas', /\buber\b|\blyft\b|metro transit|\bmta\b|\bbart\b|\bcta\b|\bwmata\b|amtrak|greyhound|\btaxi\b|parking|parkmobile|spothero|\btolls?\b|e-?zpass/],

  ['streaming', /netflix|\bhulu\b|spotify|disney ?(\+|plus)|\bhbo\b|max\.com|youtube|paramount ?(\+|plus)|peacock|apple ?tv|apple music|crunchyroll|siriusxm|twitch/],
  ['streaming', /\bamc\b|regal cinema|cinemark|cinema|theat(er|re)|ticketmaster|stubhub|seatgeek|eventbrite|steam ?games|steampowered|playstation|nintendo/],
];

// Used when no rule matches. A plain "Travel" label could mean flights,
// hotels or parking, so it is left for the person to check.
const BANK_CATEGORIES = [
  [NOT_SPENDING, /payment|fees|interest|transfer/],
  ['grocery', /grocer|supermarket/],
  ['dining', /restaurant|dining|food ?& ?drink/],
  ['flights', /airfare|airline/],
  ['hotels', /lodging|hotel/],
  ['gas', /^gas|gasoline|fuel|transportation/],
  ['streaming', /^entertainment/],
  ['catch_all', /shopping|merchandise|department|home|health|medical|personal|education|professional|automotive|bills|utilities|gifts|services/],
];

const firstMatch = (rules, text) => rules.find(([, pattern]) => pattern.test(text))?.[0];

/** { category, sure }. `sure` is false when it's only a guess. */
export function categorize(description, bankCategory = '') {
  const category =
    firstMatch(RULES, description.toLowerCase().trim()) ??
    firstMatch(BANK_CATEGORIES, bankCategory.toLowerCase().trim());
  return { category: category ?? 'catch_all', sure: category !== undefined };
}

/** A short store name, so that repeat visits group together. */
export function merchantName(description) {
  const text = description
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^(aplpay|paypal ?\*|sq ?\*|tst ?\*|sp )\s*/i, '');
  const beforeCode = text.split(/[#*]|\s\d|\d{3,}/)[0].trim();
  const words = (beforeCode || text).split(' ').slice(0, 3);
  return words.join(' ').toUpperCase();
}
