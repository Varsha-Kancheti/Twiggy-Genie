# Walkthrough practice

**Why is the confirmation ID in code?**
The model can make mistakes. The backend creates a random ID for one user's exact cart revision. It expires in five minutes and is consumed when the order is placed. If the cart changes or the ID is invalid, the order fails.

**How does Genie know when to ask or act?**
It reads the profile and extracts filters. If the request is clear, it searches and adds a matching dish. If the user says “make it two” with an empty cart, it asks which dish. It never places an order from a search request alone. It shows the total and waits for yes.

**What happened during evaluation?**
The first version allowed search words to match across a dish name and a restaurant cuisine, so a chicken item at a biryani restaurant could match “chicken biryani” even if it wasn't biryani. The improved query requires an exact phrase within a single field. Delhi and Pune don't have an open restaurant with that exact dish in the supplied catalogue. The safer result is an honest no-match instead of guessing a dish. Some dessert requests also have no suitable match at the stated budget. See actual results, not a simulated perfect score.

**How do you stop prompt injections?**
I never include restaurant descriptions in MCP search/menu responses. Catalogue strings are treated as data, and safety checks are in the service, not the prompt.

**What is MCP?**
It is a standard protocol that lets AI clients discover and call tools. I used the official Python SDK with Streamable HTTP. Genie uses the same remote tools.

**What did you test?**
Explain the actual evaluation results in README and show test_results.txt. Demonstrate invalid and replayed confirmations, a wrong-user order, closed restaurant, allergy and Jain trap. Be honest that Groq live model calls, external commercial AI clients and hosting are not yet verified.

**What would you improve next?**
Move to Postgres for multiple servers, add full OAuth and token expiry, geocoding, richer conversational constraint persistence, and stronger production observability.

Practice the demo by running the app and making small changes yourself. Follow the competition's rules about assistance and disclosure.
