# Briefline refinement progress

- Expanded Manufacturing, IT and Retail to 18 turns each. Added local speech, pace controls, speaker cues, timed analysis and automatic review.
- Added built-in and downloadable sample guidelines, outline and topic confirmation, guideline-aware live questions, and a customised example BRD. Refined the sidebar, transcript, insight and review styles.
- Real-provider check used two fictional voices in one Opus stream. Deepgram returned 3 final segments and 2 speaker labels. One OpenAI analysis returned 2 requirements and an open ERP question. Verified the live BRD. Deepgram's close acknowledgement timed out after final rows arrived. Added terminal-metadata handling and a nonfatal timeout warning.
- Regression coverage includes all 3 demos, default and customised PDF exports, prompt context, public-mode isolation, stream shutdown and speech behaviour.
- Browser smoke observed local speech start, pause and resume, mute, 4× playback, automatic review, an approved requirement, two resolved questions and the three-page customised preview. The PDF save link was generated. The in-app browser did not confirm a saved file. The example PDF was generated and visually checked separately.
- Remaining manual check: physical microphone capture and browser download on Chrome or Firefox. Steps are in the README. Public deployments remain credential-free with `PUBLIC_DEMO_ONLY=true`.
