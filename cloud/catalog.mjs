// Fixed public sources; separate opt-in per source. These are macro context, not customer demand.
const wbTerms="https://www.worldbank.org/ext/en/legal/terms-conditions/datasets";
const blsTerms="https://www.bls.gov/developers/termsOfService.htm";
export const SOURCES=Object.freeze({
 "worldbank-internet":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/IT.NET.USER.ZS?format=json&per_page=5",publisher:"World Bank",origin:"ITU",metric:"internet_users_percent",geo:"WLD",unit:"percent",frequency:"annual",series:"IT.NET.USER.ZS",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, ITU World Telecommunication/ICT Indicators Database"}),
 "worldbank-gdp":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/NY.GDP.MKTP.CD?format=json&per_page=5",publisher:"World Bank",origin:"National statistical offices, central banks, OECD and World Bank estimates",metric:"nominal_gdp",geo:"WLD",unit:"USD_current",frequency:"annual",series:"NY.GDP.MKTP.CD",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, national accounts data and OECD"}),
 "bls-us-unemployment":Object.freeze({url:"https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000",publisher:"US Bureau of Labor Statistics",origin:"US Current Population Survey",metric:"unemployment_rate_sa",geo:"USA",unit:"percent",frequency:"monthly",series:"LNS14000000",format:"bls",terms:blsTerms,attribution:"US Bureau of Labor Statistics, Current Population Survey, seasonally adjusted unemployment rate"})
});
export const MODEL="@cf/meta/llama-3.2-3b-instruct";
