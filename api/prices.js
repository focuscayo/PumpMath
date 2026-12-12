const brands = ['Esso', 'Shell', 'SPC', 'Caltex', 'Sinopec'];

function parsePrices(html) {
  const prices = {};
  for (const [, row] of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const cells = [...row.matchAll(/<td\b([^>]*)>([\s\S]*?)<\/td>/gi)];
    const grade = cells[0]?.[2].trim();
    if (!['92', '95', '98', 'Premium', 'Diesel'].includes(grade)) continue;
    const values = {};
    for (const [, attrs, text] of cells) {
      const classes = attrs.match(/\bclass=["']([^"']+)["']/i)?.[1].toLowerCase().split(/\s+/);
      const brand = brands.find(name => classes?.includes(name.toLowerCase()));
      const price = text.trim().match(/^\$(\d\.\d{2})$/);
      if (brand && price && Number(price[1]) > 0) values[brand] = price[1];
    }
    if (Object.keys(values).length) prices[grade] = values;
  }
  if (!prices['95']?.Esso) throw new Error('Incomplete price table');
  return prices;
}

module.exports = async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', 'https://focuscayo.github.io');
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'GET') return res.status(405).end();
  try {
    const response = await fetch('https://www.motorist.sg/petrol-prices', {
      signal: AbortSignal.timeout(10000)
    });
    if (!response.ok) throw new Error('Source returned ' + response.status);
    const prices = parsePrices(await response.text());
    res.json({prices, checkedAt: new Date().toISOString()});
  } catch (error) {
    console.error(error.message);
    res.status(502).json({error: 'Prices unavailable'});
  }
};
