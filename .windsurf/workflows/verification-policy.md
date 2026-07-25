---
description: Mandatory verification policy for all UI changes
---

# Verification Policy

## Rule 1: Always Verify with Playwright
- After ANY UI change, use Playwright to verify
- Take screenshots before and after
- Count elements to confirm changes
- No exceptions

## Rule 2: Pass/Fail Criteria
- **PASS**: Screenshot shows expected result + element count matches
- **FAIL**: Screenshot shows wrong result OR element count wrong
- **RETRY**: Fix and re-verify until PASS

## Rule 3: Document Results
- Save all verification screenshots
- Log element counts
- Note any errors or warnings

## Verification Commands
```javascript
// Count elements
await page.evaluate(() => document.querySelectorAll('.selector').length);

// Take screenshot
await page.screenshot({ path: 'verify.png' });

// Check console errors
await page.evaluate(() => console.errors.length);
```

## Pre-Completion Checklist
- [ ] Playwright verification performed
- [ ] Screenshot shows correct result
- [ ] Element count verified
- [ ] No console errors introduced
