// Fixed public sources; separate opt-in per source. These are macro context, not customer demand.
const wbTerms="https://www.worldbank.org/ext/en/legal/terms-conditions/datasets";
const blsTerms="https://www.bls.gov/developers/termsOfService.htm";
export const SOURCES=Object.freeze({
 "worldbank-internet":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/IT.NET.USER.ZS?format=json&per_page=5",publisher:"World Bank",origin:"ITU",metric:"internet_users_percent",geo:"WLD",unit:"percent",frequency:"annual",series:"IT.NET.USER.ZS",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, ITU World Telecommunication/ICT Indicators Database"}),
 "worldbank-gdp":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/NY.GDP.MKTP.CD?format=json&per_page=5",publisher:"World Bank",origin:"National statistical offices, central banks, OECD and World Bank estimates",metric:"nominal_gdp",geo:"WLD",unit:"USD_current",frequency:"annual",series:"NY.GDP.MKTP.CD",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, national accounts data and OECD"}),
 "worldbank-broadband":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/IT.NET.BBND.P2?format=json&per_page=5",publisher:"World Bank",origin:"ITU",metric:"fixed_broadband_per_100",geo:"WLD",unit:"per_100",frequency:"annual",series:"IT.NET.BBND.P2",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, ITU World Telecommunication/ICT Indicators Database"}),
 "worldbank-secure-servers":Object.freeze({url:"https://api.worldbank.org/v2/country/WLD/indicator/IT.NET.SECR.P6?format=json&per_page=5",publisher:"World Bank",origin:"Netcraft Secure Server Survey and World Bank population estimates",metric:"secure_servers_per_million",geo:"WLD",unit:"per_million",frequency:"annual",series:"IT.NET.SECR.P6",format:"wdi",terms:wbTerms,attribution:"World Bank, World Development Indicators, Netcraft and World Bank population estimates"}),
 "bls-us-unemployment":Object.freeze({url:"https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000",publisher:"US Bureau of Labor Statistics",origin:"US Current Population Survey",metric:"unemployment_rate_sa",geo:"USA",unit:"percent",frequency:"monthly",series:"LNS14000000",format:"bls",terms:blsTerms,attribution:"US Bureau of Labor Statistics, Current Population Survey, seasonally adjusted unemployment rate"})
});
export const MODEL="@cf/meta/llama-3.2-3b-instruct";

export const DISCOVERY=Object.freeze({
 "worldbank-catalog":Object.freeze({url:"https://api.worldbank.org/v2/topic/14/indicator?format=json&per_page=5&page=1",publisher:"World Bank",origin:"Indicator metadata catalog",format:"wdi_catalog",terms:wbTerms,attribution:"World Bank indicator catalog; verify dataset-specific rights",cooldown_hours:24}),
 "canada-catalog":Object.freeze({url:"https://open.canada.ca/data/en/api/3/action/package_search?q=business%20technology&rows=3&fl=id%2Ctitle%2Corganization%2Clicense_id%2Cmetadata_modified",publisher:"Government of Canada",origin:"Open Government metadata portal",format:"ckan_catalog",terms:"https://open.canada.ca/en/open-government-licence-canada",attribution:"Government of Canada Open Government Portal; dataset-specific rights must be checked",cooldown_hours:24})
});
export const RESEARCH_TARGETS=Object.freeze({...SOURCES,...DISCOVERY});
