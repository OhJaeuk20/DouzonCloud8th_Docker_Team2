// 백엔드(FastAPI, /api/docs) 응답 → 화면이 쓰는 모양으로 바꾸기.
// 백엔드 이름(recipeId, kcalPerServing …)은 그대로 두고, 화면 이름(id, kcal …)을 덧붙임.
// 백엔드에 아직 없는 값은 비워 두고 화면은 '-' 로 보여줌 (README 의 '백엔드에 요청할 것' 참고).

// 목록 꺼내기: 배열 그대로 / 옛 백엔드 {items} / 새 백엔드 {data:[...]}
const arr = x => (Array.isArray(x) ? x : Array.isArray(x?.data) ? x.data : x?.items || [])
const rel = g => (g && !String(g).startsWith('REL_') ? `REL_${g}` : g)

export function recipe(x) {
  if (!x) return x
  const mt = x.metrics || {}
  const cost = x.costPerServing ?? mt.costPerServing
  const priced = x.pricedRatio ?? mt.pricedRatio
  return {
    ...x,
    // 새 백엔드(snake_case) 이름 → 화면 이름
    id: x.recipe_id ?? x.recipeId ?? x.id,
    dishType: x.dishType ?? x.category ?? x.dish ?? x.categories?.[0],
    kind: x.category ?? x.categories?.[0] ?? x.dish_type ?? x.dishType,   // 요리 종류(찌개·밑반찬 …) → 예시 사진 고를 때 씀
    cookMin: x.cookMin ?? x.cook_time_min,
    imageUrl: x.imageUrl ?? x.image_url,
    costPerServing: cost,
    // 목록에는 pricedRatio 가 없어서, 1인분 1,000원 이상일 때만 재료비를 믿고 보여줌
    pricedRatio: priced ?? (cost >= 1000 ? 1 : 0),
    estCost: x.estCost ?? mt.estCostWon,
    reliability: rel(x.reliability ?? mt.reliability),
    kcal: x.kcal ?? x.kcalPerServing ?? x.nutrition?.kcal,
    proteinPer1000: x.proteinPer1000 ?? x.proteinPer1000won,
    reviewCount: x.reviewCount ?? 0,
  }
}

export function recipeDetail(x) {
  x = x?.data ?? x          // 새 백엔드는 {data:{...}} 로 감싸서 줌
  const r = recipe(x)
  const n = x.nutrition || {}
  return {
    ...r,
    sourceUrl: x.sourceUrl ?? x.source_url,
    nutrition: x.nutrition ? { ...n, kcal: n.kcal, protein: n.protein ?? n.proteinG, sodium: n.sodium ?? n.sodiumMg } : null,
    // 새 백엔드 재료: {seq, ingredient_id, name(표준명), raw_name(원문), group, amount_text, is_seasoning}
    ingredients: (x.ingredients || []).map((l, i) => ({
      ...l,
      seq: l.seq ?? i,
      grp: l.group,
      raw: l.raw_name ?? l.rawName ?? l.raw,
      rawName: l.raw_name ?? l.rawName,
      amount: l.amount_text ?? l.amount ?? l.raw,
      iid: l.iid ?? l.ingredient_id ?? l.ingredientId ?? null,
      std: l.std ?? l.name,
      seas: l.seas ?? l.is_seasoning ?? l.isSeasoning ?? /양념|소스|드레싱/.test(l.group || ''),
    })),
    // 조리 순서 글만 씀 (단계 사진은 만개의레시피 작성자 사진이라 안 씀)
    steps: (x.steps || []).map(s => ({ no: s.no, text: s.text })),
    tastes: x.tastes || [],
    reviews: x.reviews || [],
  }
}

export function menu(x) {
  if (!x) return x
  const n = x.nutrition || {}
  return {
    ...x,
    id: x.menuId ?? x.id,
    servingG: x.servingG ?? n.servingG,
    kcal: x.kcal ?? n.kcal,
    protein: x.protein ?? n.proteinG,
    sodium: x.sodium ?? n.sodiumMg,
    interestIndex: x.interestIndex ?? x.interest?.interestIndex,
    yoyPct: x.yoyPct ?? x.interest?.yoyPct,
    ytVideos: x.ytVideos ?? x.ytVideoCnt,
  }
}

const cluster = c => c && ({ ...c, id: c.clusterId ?? c.id, cookMin: c.cookMin ?? c.centerCookMin, costWon: c.costWon ?? c.centerCostWon })

export function menuDetail(x) {
  return {
    ...menu(x),
    cluster: cluster(x.cluster),
    repRecipe: x.repRecipe ? recipe(x.repRecipe) : x.repRecipeId ? { id: x.repRecipeId, title: x.repTitle } : null,
    recipes: (x.recipes || []).map(recipe),
  }
}

export const main = x => ({
  ...x,
  latestYm: x.latestYm ?? x.priceMonth ?? x.trendMonth,
  valueRecipes: arr(x.valueRecipes).map(recipe),
  popularRecipes: arr(x.popularRecipes).map(recipe),
  trendingMenus: arr(x.trendingMenus).map(menu),
  priceMovers: {
    up: arr(x.priceMovers?.up).map(mover),
    down: arr(x.priceMovers?.down).map(mover),
  },
  excluded: x.excluded || [],
})
// 백엔드는 평년 대비(vsNormalPct)로 오른 · 내린 재료를 고름
const mover = m => ({ ...m, changePct: m.changePct ?? m.vsNormalPct ?? m.yoyPct })

export const filterTags = x => (Array.isArray(x) ? { tags: x, situations: [] } : { tags: x.tags || [], situations: x.situations || [] })

// 문장으로 메뉴 추천 (GET /api/v1/recommendations/by-sentence) : {data:{title, analysis, items}} 의 snake_case 를 화면 이름으로
export const sentence = x => {
  const d = x?.data ?? x ?? {}
  const a = d.analysis || {}
  const tagObj = t => (typeof t === 'string' ? { name: t, keyword: t } : t)
  return {
    title: d.title, personalized: !!d.personalized,
    analysis: {
      tags: (a.tags || []).map(tagObj),
      wantMenus: a.want_menus || [], wantIngredients: a.want_ingredients || [],
      avoidIngredients: a.avoid_ingredients || [], avoidTags: (a.avoid_tags || []).map(tagObj),
      recentMenus: a.recent_menus || [],
    },
    // menu_id 는 실제로 레시피 번호 → 화면에서는 /recipes/<번호> 로 연결
    items: (d.items || []).map(m => ({
      menuId: m.menu_id, name: m.name, imageUrl: m.image_url, dishType: m.dish_type,
      cookMin: m.cook_min, costPerServing: m.cost_per_serving, reasons: m.reasons || [],
    })),
  }
}

export const recipes = x => ({ ...x, items: arr(x).map(recipe), excluded: x.excluded || [], total: x.total ?? x.page?.total ?? arr(x).length, size: x.size || x.page?.size || 20 })

export const byIngredients = x => arr(x).map(r => ({
  ...recipe(r),
  missing: (r.missing || []).map(m => (typeof m === 'string' ? { name: m } : { ...m, name: m.name, cost: m.cost ?? m.costWon })),
}))

export const ingredient = x => ({ ...x, id: x.ingredient_id ?? x.ingredientId ?? x.id, seas: x.seas ?? x.is_seasoning ?? x.isSeasoning ?? false })
export const ingredients = x => arr(x).map(ingredient)
export const interest = x => arr(x).map(p => ({ ...p, idx: p.idx ?? p.interestIndex }))
export const similar = x => arr(x).map(s => ({ ...s, id: s.menuId ?? s.id, menu: menu(s) }))
export const prices = x => arr(x).map(p => ({ ...p, p: p.p ?? p.pricePer100g, yoy: p.yoy ?? p.yoyPct }))
export const substitutes = x => arr(x).map(s => ({ ...s, id: s.ingredientId ?? s.id, dishType: s.dishType || s.basisName || '전체', n: s.n ?? s.evidenceCnt }))
export const pairings = x => arr(x).map(s => ({ ...s, id: s.ingredientId ?? s.id, n: s.n ?? s.coCount }))
export const trendMenus = x => arr(x).map(menu)
export const trendKeywords = x => ({
  keywords: arr(x.keywords ?? x).map(k => ({ ...k, views: k.views ?? k.ytViewSum, videos: k.videos ?? k.ytVideoCnt, recipes: k.recipes ?? k.recipeCnt })),
  videos: x.videos || [],
})

// 분석 탭: 백엔드 items → 각 탭 차트가 쓰는 모양
function groupTop(items, key, name, subName) {
  const g = new Map()
  for (const it of items) {
    if (!g.has(it[key])) g.set(it[key], { name: it[name], list: [] })
    g.get(it[key]).list.push({ name: it[subName], score: it.score })
  }
  return [...g.values()].map(v => ({ ...v, list: v.list.sort((a, b) => b.score - a.score) })).slice(0, 15)
}
export function analysis(type, x) {
  const items = x.items || []
  const map = {
    // 백엔드 분석 6 은 재료 기준 (재료 1,000원당 단백질)
    // 레시피 기준(recipes)이 있으면 그걸, 없으면 재료 기준(items) 을 막대로
    value: () => (x.recipes?.length ? x.recipes : items).map(v => (v.recipeId ? recipe(v) : { ...v, title: v.title ?? v.name, proteinPer1000: v.proteinPer1000 ?? v.proteinPer1000won })),
    clusters: () => items.map(cluster),
    network: () => {
      const nodes = [...items].sort((a, b) => (b.degree ?? 0) - (a.degree ?? 0)).slice(0, 60)
        .map(n => ({ ...n, name: n.name ?? n.label, community: n.community ?? n.communityId }))
      const ids = new Set(nodes.map(n => n.id))
      const edges = (x.edges || []).filter(e => ids.has(e.source) && ids.has(e.target))
        .map(e => ({ a: e.source, b: e.target, n: e.coCount })).sort((a, b) => b.n - a.n).slice(0, 160)
      return { nodes, edges }
    },
    similar: () => groupTop(items, 'menuId', 'name', 'similarName').map(v => ({ menu: v.name, list: v.list })),
    substitutes: () => groupTop(items, 'ingredientId', 'name', 'substituteName'),
    // 재료별 값(items)이 비면 전체 재료 시차 상관(lags)만
    // 백엔드 items 는 재료별 '평년 대비 가격 · 작년 대비 관심'이라 시차 상관이 없음 → 전체 재료 시차 상관(lags)을 막대로
    'price-interest': () => (items.length && items[0].corr !== undefined ? items : (x.lags || []).map(l => ({ ...l, name: '전체 재료' })))
      .map(c => ({ ...c, name: c.name ?? c.ingredientName, lag: c.lag ?? c.lagMonth, corr: c.corr ?? 0 })),
    // 백엔드 분석 5: 키워드별 최근 12개월 YouTube 영상 수 → 합계로 막대
    interest: () => items.map(k => ({
      ...k, name: k.name ?? k.keyword,
      interestIndex: k.interestIndex ?? (k.series || []).reduce((s, p) => s + (p.ytVideoCnt || 0), 0),
    })).sort((a, b) => b.interestIndex - a.interestIndex),
    measure: () => ({
      measure: items.map(m => ({ name: m.name ?? m.amountClass, n: m.n ?? m.cnt })),
      reliability: (x.grades || []).map(g => ({ name: g.grade, n: g.cnt })),
    }),
  }
  return { ...x, type, raw: x, items: map[type] ? map[type]() : items }   // raw: DataFrame 보기용 원본
}

export const login = x => ({
  ...(x?.data ?? x),
  ...x,
  nickname: x?.data?.nickname ?? x?.nickname,
  accessToken: x.accessToken ?? x.access_token ?? x.token,
  admin: x.admin ?? x.isAdmin ?? (x.role ? /ADMIN/i.test(x.role) : undefined),
})
// 내 정보: 새 백엔드는 {data:{email, nickname, household_size, burners, …}} (snake_case)
export const me = x => {
  const d = x?.data ?? x ?? {}
  const p = d.preferences || {}
  const t = d.taste ?? p.taste ?? {}
  // 안 먹는 재료: 이름까지 주면 그대로, 번호만 주면 "재료 #번호"로 (번호로 이름을 찾는 API 가 없음)
  const exObjs = d.excluded_ingredients ?? p.excluded_ingredients
  const exIds = d.excluded_ingredient_ids ?? p.excluded_ingredient_ids ?? []
  const excluded = exObjs ? exObjs.map(x => ({ id: x.ingredient_id ?? x.id, name: x.name })) : exIds.map(id => ({ id, name: `재료 #${id}` }))
  return { wantTagIds: [], excludeTagIds: [], wantItems: [], excludeItems: [], ...d,
    householdSize: d.householdSize ?? d.household_size ?? p.household_size ?? null, burners: d.burners ?? p.burners ?? null,
    spicy: t.spicy ?? null, soupVsDry: t.soup_vs_dry ?? null, excluded }
}

// 내 조리 기록 GET /api/v1/meals → [{ id, day(YYYY-MM-DD), recipes:[{id, title}], stars, memo }]
export const meals = x => {
  const list = arr(x?.data?.items ? x.data : x)
  return { total: x?.page?.total ?? x?.data?.page?.total ?? list.length, items: list.map(m => {
    const at = m.cooked_at ?? m.cookedAt ?? m.created_at ?? ''
    const recipes = (m.recipes ?? (m.recipe_ids || []).map(id => ({ recipe_id: id }))).map(r => ({ id: r.recipe_id ?? r.id, title: r.title ?? r.name ?? `레시피 #${r.recipe_id ?? r.id}` }))
    const rt = (m.ratings || [])[0] || {}
    return { id: m.meal_id ?? m.id, day: String(at).slice(0, 10), recipes, stars: rt.stars ?? m.stars ?? null, memo: rt.memo ?? m.memo ?? null, totalMin: m.actual_total_min ?? m.total_min ?? null }
  }) }
}

// 내 냉장고 GET /api/v1/users/me/pantry → 재료 이름 목록 [{ id, name }]
export const pantry = x => {
  const d = x?.data ?? x
  const list = Array.isArray(d) ? d : d?.ingredients ?? d?.items ?? d?.pantry ?? []
  return list.map(i => (typeof i === 'object' ? { id: i.ingredient_id ?? i.id, name: i.name } : { id: i, name: null })).filter(i => i.name)
}
export const etlRuns = x => arr(x)
export const codes = x => arr(x).map(c => ({ ...c, group: c.group ?? c.groupCode, groupNm: c.groupNm ?? c.groupName ?? c.group, name: c.name ?? c.codeNm }))
export const users = x => arr(x)
