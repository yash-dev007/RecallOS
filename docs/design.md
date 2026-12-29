[Guide](Guide.md) / Visual design

# RecallOS design guide

RecallOS helps readers explain a passage in their own words and decide what to revisit. A first visit should let someone try that sequence before creating an account. A returning learner should be able to resume it quickly.

## Visual language

Use the feel of an illustrated natural history book. Pair an expressive serif headline with practical, quiet controls. Reserve the strongest illustration for the idea being taught. Leave enough room for the reader to understand the next action.

| Role | Value | Usage |
| --- | --- | --- |
| Paper | `#fffdf7` | Landing and account backgrounds |
| Ink | `#122343` | Headlines and high-emphasis text |
| Secondary ink | `#394e6c` | Explanations and supporting copy |
| Blue | `#174fc1` | Primary actions, selected states and italic emphasis |
| Mist | `#eff5fd` | Walkthrough background and section transitions |
| Orange | `#e96424` | Small illustration details and the hero underline |

Use orange sparingly. Keep information visible without relying on color alone. Pair blue selection states with a checkmark, position, text or another visible cue. Keep inputs white with clearly visible borders and focus rings.

### Typography

- Use Georgia with Times New Roman and serif fallbacks for public display headings. Keep the weight regular. Use blue italics for a short, meaningful phrase. The hero reads “Read it. Say it back.”
- Use the shared sans-serif stack in [globals.css](../apps/web/src/app/globals.css) for controls and explanations. Keep the restored system fallbacks. The project does not bundle the Sarvam website fonts.
- Aim for 16–19px body text with 1.55–1.7 line height. Keep long explanations under 65 characters per line. Use 16px form inputs and persistent labels.
- Preserve glyphs and vowel marks in every supported Indic script (Devanagari, Bengali, Gujarati, Gurmukhi, Kannada, Malayalam, Odia, Tamil and Telugu). Set the language on translated passages. Avoid tight letter spacing and test real sentences at narrow widths.

## Layout and interaction

**Landing page.** Use the shared outer margins for the brand, hero copy and section headings. Above 1024px the frame occupies 91% of the viewport up to 1560px. Keep the text left and the illustrated lesson right. Below 768px center the copy and stack the illustration underneath. Keep the language picker and lesson title readable at 320px.

**Sample lesson.** The whale, narration and recall question tell one story. A new example should update all three together. Keep the artwork stationary. Animate the waveform during playback and provide a readable transcript when a device voice is unavailable. Language changes must update both the hero and the reading tutor.

**Walkthrough.** Show a concrete source, explanation, question and review outcome. Highlight the current step as the page moves. Allow direct jumps and scrolling in either direction. Account for the sticky header and the extra guide on small screens. Keep the sample independent of account creation.

**FAQ and closing.** Use native expandable questions with a clear open state. End the page at the ocean illustration with registration and a way back to the sample question. Keep the smooth transitions between paper, mist and sky.

**Account screens.** Login and registration share [AuthForm](../apps/web/src/components/AuthForm.tsx) and [auth.css](../apps/web/src/components/auth.css). At desktop widths, use the full-height lighthouse panel and a form up to 440px wide; at 880px and below, prioritize the form and use the horizon at the bottom. Keep registration name optional, password visibility reversible, errors close to their field/submit, a password strength meter on registration, and the login link on registration. While the session is being verified, show an auth-shaped skeleton (never a blank screen or bare spinner). Protected workspace pages show a sidebar/card skeleton via [Shell](../apps/web/src/components/Shell.tsx).

**Explanation panel.** Render tutor output in a dedicated card below the reader page text rather than inside the narrow sidebar. Include a generated status line, Listen/Stop button, close control, 72ch scrollable body with the custom scrollbar, and sources/model footer. Use a matching skeleton while generating.

**Scrollbars and icons.** All scroll areas use the global thin rounded blue-gray scrollbar in [globals.css](../apps/web/src/app/globals.css) (WebKit + Firefox). Do not use the sparkle/star icon; use text labels and the functional icon set instead.

**Motion.** Use short transitions for controls. Respect reduced motion and let the user interrupt a scroll. Keep landing-specific scroll effects in [LandingScroll](../apps/web/src/components/LandingScroll.tsx). Preserve native scrolling in study and account screens.

## Signed-in workspace

Use [Shell](../apps/web/src/components/Shell.tsx) for session handling and navigation. Both menus use the same destinations. At 1024px and above, retain the left rail and current-page highlight. Smaller screens use a collapsible menu. Reading a book keeps Library selected. Scope shared styles to [workspace.css](../apps/web/src/components/workspace.css).

| Screen | Design priorities |
| --- | --- |
| Onboarding | Keep “Make RecallOS yours” and the reader illustration beside the preference dropdowns. Stack the form below the introduction on small screens. |
| Overview | Use the sailboat and one main action. Offer an upload for an empty library, revision when due, or a Brain Test otherwise. Distinguish missing scores from zero. |
| Library | Keep search, PDF upload and manual entry easy to reach. Pair each book with its title, processing status and available study actions. |
| Reader | Give the passage the most space. Keep chapters and tutor controls independently collapsible. Show the current page in text alongside progress. |
| Brain Test | Separate material selection from the active question. Keep typed answers available if microphone permission is denied. |
| Daily Revision | Put due concepts first. Separate upcoming work and history. Make it clear when the learner is rating their own recall. |
| Knowledge Graph | Label accepted connections as Saved and put suggestions under Proposed connections. Keep nearby passages distinct from matches. Keyboard users can select nodes or use the concept picker. |
| Analytics | Label chart values and units. Keep reading activity distinct from recall scores. |
| Settings | Keep profile, preferences and privacy legible as separate groups. Reserve red for errors and destructive actions. Preserve confirmation before deletion. |

## Implementation and review

- Start with [Brand](../apps/web/src/components/Brand.tsx) and the [shared controls](../apps/web/src/components/ui.tsx). Scope public layout rules to [landing.css](../apps/web/src/app/landing.css) or the account styles. Keep shared study-area tokens in the global theme.
- Use local WebP illustrations from [public](../apps/web/public). Match the engraved blue lines, warm paper and small orange accents. Give meaningful artwork descriptive alt text and decorative images empty alt text or CSS backgrounds.
- Check 320px, 390px, 768px, 1024px and wide desktop layouts, including short windows and 200% zoom. Check focus order, keyboard operation, long translations, readable contrast and reduced motion.
- Test empty, invalid, pending, failed and successful submissions. Use simulated responses for repeatable UI checks and verify the onboarding and returning-user destinations.
- Run `npm run typecheck` and `npm test` from `apps/web`. Review rendered screenshots alongside test results.
