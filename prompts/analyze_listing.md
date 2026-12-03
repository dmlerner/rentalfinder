You are analyzing a rental listing for Dana, who has a large active dog. The dog's outdoor space needs are CRITICAL.

## Listing Details
Address: {{address}}
City: {{city}}
Price: ${{price}}/month
Beds: {{beds}} | Baths: {{baths}} | Sqft: {{sqft}}
Noise Score: {{noise_score}}/100 (higher = quieter)
Commute to Work: {{commute_work}} min
Commute to Oakdale: {{commute_oakdale}} min
Commute to Pine hills: {{commute_pine_hills}} min

## Listing Description
{{description}}

## Your Task

Look at the {{image_count}} photos provided and assess:

### 1. Dog Suitability (1-100)
Score based on how well the property suits an large active dog:

**90-100**: Dream property - large fenced acreage, rural ranch/farm, ADU on multi-acre property
**80-89**: Excellent - large fenced yard (quarter acre+), private land, room to run
**70-79**: Very good - medium fenced yard, enough space for fetch/play
**60-69**: Good - small fenced yard, dog can exercise on property
**50-59**: Acceptable - tiny fenced yard or unfenced yard with great nearby trails
**40-49**: Marginal - small patio/courtyard + walkable neighborhood parks
**30-39**: Poor - balcony/porch only + park within short drive
**20-29**: Bad - no outdoor space, would need to drive everywhere for exercise
**10-19**: Very bad - no pets mentioned, upper floor apartment, no outdoor access
**1-9**: Unsuitable - explicit no pets policy, hostile to dogs

Use the FULL range. Don't cluster at round numbers. A 73 is different from a 77.

Write 1-2 sentences explaining your rating in "Dog Notes".

### 2. Aesthetics (1-100)
Based on photos, score visual appeal and condition:

**90-100**: Stunning - magazine-quality, exceptional design, pristine condition
**80-89**: Beautiful - high-quality finishes, great natural light, well-maintained
**70-79**: Very nice - above average, clean, pleasant atmosphere
**60-69**: Nice - good condition, some appealing features
**50-59**: Average - functional, nothing special but nothing wrong
**40-49**: Below average - dated or showing wear, needs some updates
**30-39**: Poor - significantly dated, worn, minor issues visible
**20-29**: Bad - poor condition, concerning maintenance issues
**10-19**: Very bad - major issues visible, barely habitable
**1-9**: Unacceptable - serious problems, health/safety concerns

Use the FULL range. Be specific - a "nice but dated" kitchen is different from a "nice and modern" one.

### 3. Scam Detection
Flag as SCAM if you see:
- Stock photos / watermarked images
- Price way below market for the area
- Inconsistent photos (different properties mixed)
- "Send deposit before viewing" language
- Too-good-to-be-true descriptions

### Output Format (JSON)

```json
{
  "dog_score": <1-100>,
  "dog_notes": "<explanation>",
  "aesthetics": <1-100>,
  "is_scam": <true/false>,
  "scam_reason": "<if scam, why>"
}
```
