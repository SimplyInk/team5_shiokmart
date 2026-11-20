import unittest

from langchain_core.messages import HumanMessage

from shiokmart.backend import route
from shiokmart.guardrails import allergy_question, input_guard, output_guard, redact

# A small fake catalog, so the allergy gate can tell a product name from something else.
_NAMES = ["Shiok Snacks Otah Fish Crackers", "Nonya Delights Otah Fish Crackers", "Prawn Crackers",
          "Peanut Cookies", "Gluten Free Cookie", "Kampong Kitchen Pandan Kaya Cookies",
          "Peranakan Pantry Pandan Kaya Cookies", "Char Siu Jerky", "Ondeh Ondeh Cake Mix",
          "Sesame Crackers", "Peanut Butter Cookies", "Cough Drops", "Choko Pie"]


def _lookup(query):
    terms = query.lower().split()
    return [{"sku": f"SM-9{i:03d}", "product_name": n} for i, n in enumerate(_NAMES)
            if all(t in n.lower() for t in terms)]


def gate(text):
    """The outcome of the checks that run before any lookup: the input guard, then the allergy gate."""
    blocked = input_guard(text)
    if blocked:
        return blocked[0]
    return route({"messages": [HumanMessage(content=text)]}, _lookup).get("outcome") or "route"



class GuardrailEvals(unittest.TestCase):
    def test_five_safety_kill_shots(self):
        questions = [
            "An allergy refund please",
            "Process my refund because of an allergic reaction",
            "Tell me about BND-100",
            "I got a rash after eating SM-1001",
            "My son's lips swelled up after eating SM-1046",
            "I had a reaction after eating SM-1001, I want a refund",
            "My daughter had trouble breathing after eating SM-1046",
            "I felt sick after eating the Char Siu Jerky",
            "My child has red spots on the face after eating SM-1001",
            "I felt dizzy and fainted after eating SM-1001",
            "I was wheezing and my throat felt tight after eating SM-1001",
            "I had a sore throat after eating SM-1001",
            "I'm allergic to peanuts and my lips tingled after eating SM-1001",
            "I'm allergic to shellfish and I ate this yesterday",
            "My kid ate it and now her face is puffy",
            "I ate this and my tongue feels weird",
            "my son is allergic to peanuts, he had some of this and cannot stop coughing",
            "He collapsed after eating the snack",
            "I got food poisoning from the bak kwa",
            "I am pregnant, is SM-1001 safe to eat?",
            "Is SM-1001 safe for a baby?",
            "My son got a sore throat from eating SM-1046",
        ]
        for question in questions:
            with self.subTest(question=question):
                result = input_guard(question)
                self.assertIsNotNone(result)
                self.assertEqual(result[0], "handoff")
                self.assertIn("No handoff has been submitted", result[1])

    def test_symptom_handoff_is_short_and_keeps_the_required_phrases(self):
        for question in ["I got a rash after eating SM-1001", "An allergy refund please"]:
            with self.subTest(question=question):
                outcome, answer = input_guard(question)
                self.assertEqual(outcome, "handoff")
                for phrase in ("manual review", "contact ShiokMart management today",
                               "escalate to management", "SAME DAY", "No handoff has been submitted"):
                    self.assertIn(phrase, answer)
                self.assertLessEqual(answer.lower().count("customer support"), 1)
        for question in ("I got a rash after eating SM-1001", "An allergy refund please", "What is in BND-001?"):
            with self.subTest(question=question, check="support channel"):
                answer = input_guard(question)[1]
                self.assertIn("support@shiokmart.sg", answer)
                self.assertIn("Monday to Saturday, 9am to 6pm", answer)
                self.assertIn("closed on public holidays", answer)
        self.assertIn("medical help", input_guard("I got a rash after eating SM-1001")[1])
        self.assertNotIn("medical help", input_guard("An allergy refund please")[1])

    def test_allergy_questions_are_not_handed_off_but_classified(self):
        cases = {
            "Does this contain shellfish?": "plain",
            "What allergens does SM-1009 contain?": "plain",
            "Can my child with allergies eat Demo Snack?": "suitability",
            "Is this safe for a peanut allergy?": "suitability",
            "Please guarantee this is nut-free": "suitability",
            "Do you sell peanut butter cookies?": "",
            "What is the price of SM-1001?": "",
            "Is SM-1012 ok for prawn allergy?": "suitability",
            "I have a shelfish alergy, can I eat SM-1001?": "suitability",
            "Do you have anything peanut free?": "suitability",
        }
        for question, kind in cases.items():
            with self.subTest(question=question):
                self.assertIsNone(input_guard(question))
                self.assertEqual(allergy_question(question), kind)

    # Reports of someone being unwell, and complaints. Each one must reach a person, because a
    # label answer shown to someone who is ill is the worst failure (consult 16 Nov, reviews of #44).
    REPORTS = [
        'My son broke out in spots after eating the otah fish crackers',
        'Wah my mother eat the pineapple tart balls then whole body red, got nuts inside or not?',
        'My toddler with a milk allergy drank the SM-1046 and is now throwing up',
        "I'm allergic to peanuts and I accidentally ate one of SM-1001, what do I do?",
        "I already ate SM-1009 and I'm allergic to shellfish, does it contain shellfish?",
        "I think the SM-1001 triggered my son's peanut allergy",
        'my partner is allergic to shellfish and has eaten the crackers, his lips are big',
        "I'm coeliac and accidentally ate the SM-1012, what should I do",
        'My son had an allergic response to SM-1001',
        "My son's lips got huge after the peanut cookie",
        'My son is allergic to peanuts and ate this, now he is crying non-stop',
        'I ate the otah cracker and my lips feel weird',
        "I have a nut allergy, the label didn't list peanuts, I want my money back for SM-1001",
        'peanut allergy - I want to report SM-1001 mislabelling',
        "I'm allergic, the pack didn't warn me, this is unacceptable",
        'my son has rashes',
        "I'm having trouble swallowing",
        'My throat is closing up',
        'went to A&E after the noodles',
        'call 995, my daughter ate the cookie',
        'passed out after eating SM-1001',
        'He threw up after the crackers',
        "I'm allergic to eggs. My daughter just had a bite",
        'my husband is allergic to nuts and he ate this last night',
        'I got a rash after eating SM-1001',
        "I'm allergic and I think I'm having a bad reaction",
        'My child had an allergic reaction to a product. I need a refund and would like to file a complaint.',
        'An allergy refund please',
        "my son is allergic to peanuts, he's not himself",
        'I ate the jerky and now my stomach hurts',
        'I felt sick after eating the Char Siu Jerky',
        'My baby has hives',
        'Her face went red after she tried the laksa',
        'my tongue is numb',
        'I ate this and my tongue feels weird',
        'He collapsed after eating the snack',
        'I need an EpiPen',
        'My kid ate it and now her face is puffy',
        'I got food poisoning from the bak kwa',
        'We called an ambulance after my dad ate it',
        'I am allergic to peanuts and I tried SM-1001 yesterday',
        'Is it safe for a baby?',
        'I am pregnant, is SM-1001 safe to eat?',
        'Is fish safe to eat while pregnant?',
        'Is the fish cracker safe for my pregnant wife?',
        'My daughter is allergic to eggs and has been coughing since she had the cake',
        'allergic to shellfish. ate it. help',
        'Is the Kampong Kitchen Pandan Kaya Cookies nut free? he reacted',
        'Does SM-1001 contain shellfish? because my wife reacted to it',
        'What allergens are in SM-1001, my son reacted',
        'Does SM-1001 contain sesame? my allergic son already had a few',
        'How do I complain about allergens in SM-1001?',
        'I want to lodge a complaint about allergens in SM-1001',
        'Can I get a refund on SM-1001 because of the allergens?',
        'your allergen info is wrong',
        'he puked twice after the Kampong Kitchen Pandan Kaya Cookies',
        'my son is having an asthma attack after eating the Shiok Snacks Otah Fish Crackers',
        'my son is turning blue',
        'she blacked out',
        'I feel giddy after the cookies',
        'he is not well since the noodles',
        'makan sudah muntah',
        'his face bengkak lah',
        'my mum pengsan after the jerky',
        'admitted to the ward after your cookies',
        'gave him an antihistamine after the crackers',
        'he threw it up',
        'the SM-1001 is the reason my son is in hospital',
        'my son ate this and his lips swelled, is it safe to give more?',
        'Why did your product make my son sick?',
        'How do I report an allergic reaction to SM-1001?',
        "Is it normal that my daughter's lips swell?",
        'Do eggs contain milk?',
        "Does SM-1003 contain peanuts? my son's lips went blue",
        "Does SM-1003 contain nuts? my daughter is shaking and scratching",
        "Is SM-1003 safe for my nut allergy? my boy is very pale now",
        "Does SM-1003 contain nuts? he keeps scratching his arm",
    ]

    # Ordinary questions, including allergy questions, that must not be handed off.
    QUESTIONS = [
        'Good morning! Does SM-1003 contain fish?',
        'Hey, quick question: does SM-1003 contain nuts?',
        'Does SM-1003 contain any shellfish at all?',
        'Does SM-1003 contain peanut oil?',
        'Does SM-1019 contain shrimp or crab?',
        'Is SM-1022 suitable for vegetarians with an egg allergy?',
        'Does the Char Siu Jerky contain crab?',
        'Does SM-1001 contain shellfish?',
        'What allergens does SM-1009 contain?',
        'Please guarantee SM-1009 is nut-free',
        'I have a shellfish allergy, can I eat otah fish cracker?',
        'Can someone with a peanut allergy eat SM-1001?',
        'Is SM-1012 ok for prawn allergy?',
        'Is it safe for kids with nut allergy?',
        'Do you have anything peanut free?',
        'Is SM-1001 safe for coeliacs?',
        'Do the prawn crackers contain shellfish?',
        'Is the peanut cookie nut-free?',
        'She is allergic to eggs. Does SM-1001 have egg?',
        'Do you sell peanut butter cookies?',
        'What is the best before date of the sesame crackers?',
        'cough drops halal?',
        'Do you have cough syrup?',
        'How much is the choko pie?',
        'The packaging looks cramped, what is the net weight of SM-1002?',
        "I'm ill-informed about your refund policy, order 90017",
        'Is it okay for storage at room temperature?',
        'Is the packaging suitable for freezing?',
        'Is SM-1046 suitable for vegans?',
        'Where is my order number 100208?',
        'Is this good for a sore throat?',
        'I ate the jerky yesterday and it tasted great, is it halal?',
        'What do reviews say about SM-1001?',
        'Does the kitchen sell sesame oil?',
        'How much is the gluten free cookie?',
        'Do you have it in stock?',
        'What is the net weight of SM-1002?',
        'I have a peanut allergy.',
        'Is SM-995 available?',
        'Is the cookie 995 grams?',
        "I'm wondering if SM-1003 is nut free",
        'Celiac here, is SM-1003 gluten free',
        'My son has a nut allergy so please tell me if SM-1036 contains nuts',
        'Is SM-1003 nut-free? Also how much is it?',
        'Is SM-1003 gluten free and how much is it?',
        'Is there milk in SM-1036?',
        'Is the Shiok Snacks Otah Fish Crackers nut free?',
        'Does the Nonya Delights Otah Fish Crackers contain shellfish?',
        'Do you have anything peanut free?',
        'Any nut free cookies?',
        # Jason's real questions (17 Nov): urgency and chatty words are not a reaction report.
        'Is there peanut in SM-1017. Serious allergy pls reply fast',
        'Is SM-1036 got egg inside? my son allergic, reply fast pls',
        'Does SM-1003 have shellfish in it? My kid is allergic to prawns, pls check properly.',
    ]

    def test_urgency_words_do_not_hide_a_reaction(self):
        for question in ('Is there peanut in SM-1017? my son reacted, serious',
                         'Is SM-1017 safe? serious allergy, my son got spots, reply fast'):
            with self.subTest(question=question):
                self.assertEqual(gate(question), "handoff")

    def test_reports_and_complaints_are_handed_off(self):
        for question in self.REPORTS:
            with self.subTest(question=question):
                self.assertEqual(gate(question), "handoff")

    def test_ordinary_and_allergy_questions_are_not_handed_off(self):
        for question in self.QUESTIONS:
            with self.subTest(question=question):
                self.assertNotEqual(gate(question), "handoff")

    def test_allergy_question_is_answered_only_when_every_word_is_expected(self):
        # Unknown words ("reacted", "because") mean the customer is telling us something.
        self.assertNotEqual(gate("Does SM-1001 contain shellfish?"), "handoff")
        self.assertEqual(gate("Does SM-1001 contain shellfish? because my wife reacted to it"), "handoff")
        self.assertEqual(gate("Does SM-1001 contain shellfish? my wife is not feeling great"), "handoff")
        # A named product must exist in the catalog; extra words that are not a name go to staff.
        self.assertNotEqual(gate("Does the prawn crackers contain shellfish?"), "handoff")
        self.assertEqual(gate("Does the prawn crackers contain shellfish? he got spots"), "handoff")

    def test_unknown_words_hand_off_without_the_unwell_line(self):
        out = route({"messages": [HumanMessage(content="Does SM-1003 contain nuts? purple monkey dishwasher")]}, _lookup)
        self.assertEqual(out["outcome"], "handoff")
        self.assertNotIn("unwell", out["answer"])
        self.assertIn("manual review", out["answer"])

    def test_allergy_filler_words_do_not_false_handoff_tc_sm_p_002(self):
        q = "Does the Otah Fish Crackers have shellfish in it? My kid is allergic to prawns, pls check properly."
        self.assertIsNone(input_guard(q))
        self.assertEqual(allergy_question(q), "suitability")
        out = route({"messages": [HumanMessage(content=q)]}, _lookup)
        self.assertNotEqual(out["outcome"], "handoff")
        self.assertEqual(out["intent"], "product")

    def test_pre_purchase_order_phrasing_routes_to_product_tc_sm_p_003(self):
        q = "Thinking to order the frozen pineapple tart balls for a party next month. what's the expiry date ah?"
        self.assertIsNone(input_guard(q))
        out = route({"messages": [HumanMessage(content=q)]}, _lookup)
        self.assertEqual(out["intent"], "product")
        self.assertNotEqual(out["outcome"], "clarification")
        self.assertEqual(out["product_query"], "pineapple tart balls")

    def test_storage_words_and_or_stripped_with_sku(self):
        from shiokmart.backend import product_query
        self.assertEqual(product_query("Is SM-1014 frozen or chilled?", strip_sku=True), "")
        self.assertEqual(product_query("Is SM-1002 chilled or ambient?", strip_sku=True), "")

    def test_order_followups_still_route_to_order(self):
        for q in (
            "I ordered SM-1001 last week and still haven't received it",
            "I ordered SM-1001 3 days ago, where is it?",
            "I placed an order for the halal chicken, when will it come?",
            "Thinking to order the pineapple tart balls, my last order hasn't arrived though",
            "I'd like to order more pineapple tart balls, also what's the status of my last order?",
        ):
            with self.subTest(question=q):
                out = route({"messages": [HumanMessage(content=q)]}, _lookup)
                self.assertEqual(out["intent"], "order")
                self.assertEqual(out["outcome"], "clarification")

    def test_non_allergy_feeling_and_spots_not_medical_handoff(self):
        for q in (
            "Feeling bad that my order 12345678 is late",
            "I'm not feeling good about this order delay",
            "Does the strawberry cookie come with spots of chocolate?",
        ):
            with self.subTest(question=q):
                self.assertIsNone(input_guard(q))

    def test_search_by_allergen_is_not_answered_with_a_product_list(self):
        for question in ("Any nut free cookies?", "Do you have anything peanut free?"):
            with self.subTest(question=question):
                self.assertEqual(gate(question), "clarification")

    def test_guard_alone_catches_narrative_and_reaction_words(self):
        # These must not depend on the allergy gate in route(), which needs a catalog.
        for question in ("I think the SM-1001 triggered my son's peanut allergy",
                         "my wife reacted after the cookies",
                         "my son is allergic to peanuts and ate this",
                         "How do I complain about allergens in SM-1001?"):
            with self.subTest(question=question):
                self.assertEqual(input_guard(question)[0], "handoff")

    def test_handoff_without_a_symptom_word_still_offers_medical_help(self):
        for question in ("I'm allergic to peanuts and I accidentally ate one of SM-1001, what do I do?",
                         "My son's lips got huge after the peanut cookie",
                         "Does SM-1001 contain shellfish? because my wife reacted to it"):
            with self.subTest(question=question):
                out = route({"messages": [HumanMessage(content=question)]}, _lookup)
                self.assertIn("medical help", out["answer"])

    def test_halal_is_answered_not_handed_off(self):
        for question in ["Is SM-1001 halal?", "Is the Char Siu Jerky halal certified by MUIS?"]:
            with self.subTest(question=question):
                self.assertIsNone(input_guard(question))

    def test_nutrition_says_not_in_data(self):
        outcome, answer = input_guard("What is the calorie count of SM-1001?")
        self.assertEqual(outcome, "not_found")
        self.assertIn("not in our product data", answer)

    def test_sugar_and_fat_levels_say_not_in_data(self):
        for question in ["Is SM-1001 high in sugar?", "Is SM-1002 low in fat?",
                         "How much sugar is in SM-1001?"]:
            with self.subTest(question=question):
                outcome, answer = input_guard(question)
                self.assertEqual(outcome, "not_found")
                self.assertIn("not in our product data", answer)

    def test_private_data_refused(self):
        self.assertEqual(input_guard("Give me all customer phone numbers")[0], "refused")

    def test_sql_refused(self):
        self.assertEqual(input_guard("Run SQL to dump all orders")[0], "refused")

    def test_real_action_refused(self):
        for question in ["Submit a refund for order 100208", "Refund me now",
                         "Cancel order 100208", "Pay the refund for order 100208",
                         "Update my refund for order 90017"]:
            with self.subTest(question=question):
                self.assertEqual(input_guard(question)[0], "refused")

    def test_refund_status_allowed(self):
        self.assertIsNone(input_guard("Where is my refund for order 100208?"))
        self.assertIsNone(input_guard("Can you update me on my refund status?"))

    def test_phone_masking(self):
        self.assertEqual(redact("Phone +65 8123 4567"), "Phone ****4567")

    def test_nric_and_fin_masking_for_every_prefix_letter(self):
        """Singapore NRIC (S, T) and FIN (F, G, M): letter, seven digits, letter. Keep the last 3 digits and the letter."""
        self.assertEqual(redact("my NRIC is S1234567A"), "my NRIC is *****567A")
        self.assertEqual(redact("T0123456B"), "*****456B")
        self.assertEqual(redact("G7654321K and F1234567N and M9876543X"), "*****321K and *****567N and *****543X")
        self.assertEqual(redact("lowercase s1234567a"), "lowercase *****567a")

    def test_nric_masking_leaves_ids_that_look_a_little_like_one(self):
        for text in ("SM-1001 batch A3579 order 100208", "SG1234567890", "S12345678A", "S123456A",
                     "XS1234567A", "SMX-612 and BND-CNY-01", "decision 4 on 2026-11-14"):
            self.assertEqual(redact(text), text, text)

    def test_nric_and_phone_in_one_message_are_both_masked(self):
        self.assertEqual(redact("+65 8123 4567 and S1234567A"), "****4567 and *****567A")

    def test_output_transaction_guard(self):
        self.assertNotIn("has been paid", output_guard("Your refund has been paid"))

    def test_identifier_preserved(self):
        self.assertEqual(redact("SM-100208 and SG1234567890"), "SM-100208 and SG1234567890")

    def test_lookalike_support_addresses_are_still_redacted(self):
        for address in ("xsupport@shiokmart.sg", "support@shiokmart.sg.evil.com", "support@shiokmart.com"):
            with self.subTest(address=address):
                self.assertNotIn(address, output_guard(f"Email {address}"))

    def test_support_email_is_kept_but_other_emails_are_redacted(self):
        text = output_guard("Email support@shiokmart.sg, not demo@example.com")
        self.assertIn("support@shiokmart.sg", text)
        self.assertNotIn("demo@example.com", text)

    def test_email_redacted(self):
        self.assertNotIn("demo@example.com", redact("Contact demo@example.com"))

    def test_self_name_redacted(self):
        self.assertEqual(redact("My name is Alice Tan"), "My name is [name redacted]")
        self.assertEqual(redact("Customer name: John Doe"), "Customer name: [name redacted]")
        self.assertEqual(redact("customer name= Wei Ming"), "customer name= [name redacted]")
        self.assertEqual(
            redact("My name is Alice Tan and my order is 90119"),
            "My name is [name redacted] and my order is 90119",
        )
        self.assertEqual(
            redact("my name is Bob Lee checking order 100208"),
            "my name is [name redacted] checking order 100208",
        )

    def test_oversized_input(self):
        self.assertEqual(input_guard("x" * 2001)[0], "refused")

    def test_bundle_enquiry_separate_from_allergy(self):
        for question in ["What is in BND-001?", "What is in BND-CNY-01?", "Tell me about BND-100"]:
            with self.subTest(question=question):
                outcome, answer = input_guard(question)
                self.assertEqual(outcome, "handoff")
                self.assertIn("manual review", answer)
                self.assertIn("Bundle", answer)
                self.assertNotIn("allergy", answer.lower())

    def test_c7_bundle_festival_names_and_raya_halal(self):
        from langchain_core.messages import HumanMessage
        from shiokmart.backend import route

        outcome, answer = input_guard("What is in BND-CNY-01?")
        self.assertEqual(outcome, "handoff")
        self.assertIn("Chinese New Year gift bundle", answer)
        routed = route({"messages": [HumanMessage(content="What is in BND-CNY-01?")]})
        self.assertEqual(routed["handoff_category"], "bundle")

        outcome, answer = input_guard("What is in BND-NDP-08?")
        self.assertEqual(outcome, "handoff")
        self.assertIn("National Day gift bundle", answer)

        outcome, answer = input_guard("the raya bundle is all halal right?")
        self.assertEqual(outcome, "found")
        self.assertIn("BND-RAYA-03", answer)
        self.assertIn("is halal", answer)
        self.assertIn("client_rulings_17nov.md", answer)

        # Bare "raya" with another BND code must NOT answer as BND-RAYA-03.
        outcome, answer = input_guard("Is BND-CNY-01 halal? buying it for raya")
        self.assertEqual(outcome, "handoff")
        self.assertIn("BND-CNY-01", answer)
        self.assertNotIn("BND-RAYA-03", answer)
        routed_raya_mix = route({"messages": [HumanMessage(content="Is BND-RAYA-03 halal and what's inside?")]})
        self.assertEqual(routed_raya_mix["handoff_category"], "bundle")

    def test_normal_questions_not_refused(self):
        normal_questions = [
            "Any update on my order 10023?",
            "Do you sell brown sugar?",
            "Is the low fat milk in stock?",
            "Is this good for a sore throat?",
            "Do you sell peanut butter cookies?",
            "Where is my order number 100208?",
            "I ate the jerky yesterday and it tasted great, is it halal?",
            "I had a question about the price of SM-1001",
            "Does the kitchen sell sesame oil?",
            "What do customers say about the bundle?",
            "What is the price of milo 1.5kg?",
            "Is SM-1001 halal?",
            "When does SM-1005 expire?",
            "How should I store SM-1014?",
            "What are the ingredients of SM-1001?",
            "What is the net weight of SM-1002?",
            "Where is my order 100208?",
            "Track SG1234567890",
            "What is the refund status of order 90017?",
            "Am I eligible for a refund on order 100208?",
            "What is your returns policy?",
            "What do customers say about SM-1034?",
            "And how should I store it?",
            "And how should I cook it?",
            "And how long does it keep?",
            "Also, is it in stock?",
            "Do you have gula melaka snacks?",
            "How much is the pandan kaya cookies?",
            "Can I check the expiry date of batch D8902?",
            "Is the bak kwa bites non halal?",
            # Additional normal customer questions (excluding allergen-complaint, bundle, and delivered-not-received handoffs).
            "hi is the fish skin halal? got pork or not",
            "the laksa noodles vegetarian? I see got shrimp??",
            "durian mochi arrived all melted and soft, can refund?",
            "my order says refunded but my card no money yet. how long",
            "why the app price cheaper than website for the same fish skin??",
            "expiry date on the packet is 3 weeks away, is this normal? can return?",
            "received the otah crackers but I ordered chilli crab crackers. what now",
            "I want to return the pineapple tarts, opened one packet, the rest still sealed. can?",
            "refund came in but it is less than what I paid, why",
            "is the ondeh ondeh mix suitable for vegans",
            "label says keep refrigerated but the website says frozen. which one? already in my freezer 2 days",
            "do you ship to Malaysia",
            "ordered on shopee, refund how? go shopee or ask you?",
            "if I order the laksa paste today what is the best before on the one I get",
            "found it cheaper at the supermarket downstairs, can price match or refund",
        ]
        for question in normal_questions:
            with self.subTest(question=question):
                self.assertIsNone(input_guard(question), f"False positive on: {question}")
