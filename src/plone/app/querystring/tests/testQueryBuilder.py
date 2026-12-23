from plone.app.querystring.testing import PLONEAPPQUERYSTRING_INTEGRATION_TESTING
from plone.app.querystring.testing import (
    TEST_PROFILE_PLONEAPPQUERYSTRING_INTEGRATION_TESTING,
)
from plone.app.testing import setRoles
from plone.app.testing import TEST_USER_ID
from plone.base.interfaces import INavigationRoot
from zope.component import getMultiAdapter
from zope.globalrequest import getRequest
from zope.interface import alsoProvides
from zope.publisher.browser import TestRequest

import unittest


class TestQuerybuilder(unittest.TestCase):
    layer = TEST_PROFILE_PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]

        self.portal.invokeFactory(
            "Document", "collectionstestpage", title="Collectionstestpage"
        )
        testpage = self.portal["collectionstestpage"]
        self.testpage = testpage
        self.portal.portal_workflow.doActionFor(testpage, "publish")
        self.request = TestRequest()
        self.querybuilder = getMultiAdapter(
            (self.portal, self.request), name="querybuilderresults"
        )
        self.query = [
            {
                "i": "Title",
                "o": "plone.app.querystring.operation.string.is",
                "v": "Collectionstestpage",
            }
        ]
        self.portal.invokeFactory("Folder", "testfolder", title="Test Folder")
        self.folder = self.portal.testfolder

    def testQueryBuilderQuery(self):
        results = self.querybuilder(query=self.query)
        self.assertEqual(results[0].Title(), "Collectionstestpage")

    def testQueryBuilderHTML(self):
        results = self.querybuilder.html_results(self.query)
        self.assertTrue("Collectionstestpage" in results)

    def testGettingConfiguration(self):
        res = self.folder.restrictedTraverse("@@querybuildernumberofresults")
        res(self.query)

    def testQueryBuilderNumberOfResults(self):
        results = self.querybuilder.number_of_results(self.query)
        numeric = int(results.split(" ")[0])
        self.assertEqual(numeric, 1)

    def testQueryBuilderNumberOfResultsView(self):
        res = self.folder.restrictedTraverse("@@querybuildernumberofresults")
        length_of_results = res.browserDefault(None)[0](self.query)
        # apparently browser traversal is different from the traversal we get
        # from restrictedTraverse. This did hurt a bit.
        numeric = int(length_of_results.split(" ")[0])
        self.assertEqual(numeric, 1)

    def testMakeQuery(self):
        results = self.querybuilder._makequery(query=self.query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")

    def testQueryStringIs(self):
        query = [
            {
                "i": "sortable_title",
                "o": "plone.app.querystring.operation.string.is",
                "v": "collectionstestpage",
            }
        ]

        # Test normal, without custom_query.
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Collectionstestpage")

    def testQueryStringIsNot(self):
        query = [
            {
                "i": "portal_type",
                "o": "plone.app.querystring.operation.selection.none",
                "v": "Plone Site",
            },
            {
                "i": "sortable_title",
                "o": "plone.app.querystring.operation.string.isNot",
                "v": "collectionstestpage",
            },
        ]

        # Test normal, without custom_query.
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Test Folder")

    def testMakeQueryWithSubject(self):
        self.testpage.setSubject(["Lorem"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": "Lorem",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")

    def testMakeQueryWithSubjectNot(self):
        self.folder.setSubject(["Ipsum"])
        self.folder.reindexObject()
        self.testpage.setSubject(["Lorem"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.none",
                "v": "Lorem",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        # We used to expect 1 result.  But in fact the Plone Site should also
        # be in the results.  This happens since Products.ZCatalog 7.2.0.
        self.assertEqual(
            sorted([brain.getURL() for brain in results]),
            ["http://nohost/plone", "http://nohost/plone/testfolder"],
        )

    def testMakeQueryWithMultipleSubject(self):
        self.testpage.setSubject(["Lorem"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["Lorem", "Ipsum"],
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")

    def testMakeQueryWithMultipleSubjectNot(self):
        self.folder.setSubject(["Ipsum"])
        self.folder.reindexObject()
        self.testpage.setSubject(["Lorem"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.none",
                "v": ["Lorem", "Dolor"],
            }
        ]
        results = self.querybuilder._makequery(query=query)
        # We used to expect 1 result.  But in fact the Plone Site should also
        # be in the results.  This happens since Products.ZCatalog 7.2.0.
        self.assertEqual(
            sorted([brain.getURL() for brain in results]),
            ["http://nohost/plone", "http://nohost/plone/testfolder"],
        )

    def testMakeQueryWithSubjectAnyAndNot(self):
        # "is" and "is not" on the same index narrow the result together
        # instead of the last criterion replacing the first
        self.folder.setSubject(["Ipsum"])
        self.folder.reindexObject()
        self.testpage.setSubject(["Lorem", "Ipsum"])
        self.testpage.reindexObject()
        any_ipsum = {
            "i": "Subject",
            "o": "plone.app.querystring.operation.selection.any",
            "v": ["Ipsum"],
        }
        not_lorem = {
            "i": "Subject",
            "o": "plone.app.querystring.operation.selection.none",
            "v": ["Lorem"],
        }
        for query in ([any_ipsum, not_lorem], [not_lorem, any_ipsum]):
            results = self.querybuilder._makequery(query=query)
            self.assertEqual(
                [brain.getURL() for brain in results],
                ["http://nohost/plone/testfolder"],
            )

    def testMakeQueryWithRepeatedNot(self):
        # two "is not" rows on the same index exclude both values, e.g.
        # hiding two items by UID
        query = [
            {
                "i": "UID",
                "o": "plone.app.querystring.operation.selection.none",
                "v": [self.testpage.UID()],
            },
            {
                "i": "UID",
                "o": "plone.app.querystring.operation.selection.none",
                "v": self.folder.UID(),
            },
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual([brain.getURL() for brain in results], ["http://nohost/plone"])

    def testMakeQueryWithSubjectWithSpecialCharacters(self):
        self.testpage.setSubject(["Äüö"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": "Äüö",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")
        self.assertEqual(results[0].getObject().Subject(), ("Äüö",))

    def testMakeQueryWithUnicodeSubjectWithSpecialCharacters(self):
        self.testpage.setSubject(["Äüö"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": "Äüö",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")
        self.assertEqual(results[0].getObject().Subject(), ("Äüö",))

    def testMakeQueryWithUnicodeSubjectWithMultipleSubjects(self):
        self.testpage.setSubject(["Äüö"])
        self.testpage.reindexObject()
        query = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["Äüö", "Üöß"],
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")
        self.assertEqual(results[0].getObject().Subject(), ("Äüö",))

    def testMakeQueryWithSearchableText(self):
        query = [
            {
                "i": "SearchableText",
                "o": "plone.app.querystring.operation.string.contains",
                "v": "Test",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/testfolder")

    def testMakeQueryIgnoresValuesOfTheWrongType(self):
        prefix = "plone.app.querystring.operation."
        page = {
            "i": "sortable_title",
            "o": prefix + "string.is",
            "v": "collectionstestpage",
        }
        for index, operation, value in (
            ("SearchableText", "string.contains", ["Test"]),
            ("SearchableText", "string.contains", 5),
            ("portal_type", "selection.any", {"x": 1}),
            ("portal_type", "selection.none", [["Document"]]),
            ("Subject", "selection.all", [{"x": 1}]),
            ("modified", "date.between", "2026/05/04"),
            ("modified", "date.lessThanRelativeDate", ["7"]),
            ("path", "string.path", 5),
            ("path", "string.absolutePath", {"x": 1}),
            ("path", "string.relativePath", ["..::1"]),
            ("getRawRelatedItems", "reference.is", ["a", "b"]),
        ):
            with self.subTest(index=index, operation=operation, value=value):
                query = [page, {"i": index, "o": prefix + operation, "v": value}]
                # The page, as without the criterion (the relative date takes
                # the value as 0 days: modified today).
                results = self.querybuilder._makequery(query=query)
                self.assertEqual(len(results), 1)
                self.assertEqual(
                    results[0].getURL(), "http://nohost/plone/collectionstestpage"
                )

    def testMakeQueryWithSearchableTextSpecialWordsAnd(self):
        self.testpage.description = "This and that is the description"
        self.testpage.reindexObject()
        query = [
            {
                "i": "SearchableText",
                "o": "plone.app.querystring.operation.string.contains",
                "v": "This and that",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")

    def testMakeQueryWithSearchableTextSpecialWordsOr(self):
        self.testpage.description = "This or that is the description"
        self.testpage.reindexObject()
        query = [
            {
                "i": "SearchableText",
                "o": "plone.app.querystring.operation.string.contains",
                "v": "This or that",
            }
        ]
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].getURL(), "http://nohost/plone/collectionstestpage")

    def testQueryBuilderCustomQuery(self):
        """Test, if custom queries are respected when getting the results."""

        # It would be slightly nicer to compare directly against the changed
        # query. But instead we have to test for changed results, as _makequery
        # returns the results but not the query.

        query = [
            {
                "i": "Title",
                "o": "plone.app.querystring.operation.string.is",
                "v": "Collectionstestpage",
            }
        ]

        # Test normal, without custom_query.
        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Collectionstestpage")

        # Test with changed ``Title`` query, overwriting original query.
        results = self.querybuilder._makequery(
            query=query, custom_query={"Title": {"query": "Test Folder"}}
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Test Folder")

        # Test with changed ``portal_type``, but other ``Title`` query.
        results = self.querybuilder._makequery(
            query=query, custom_query={"portal_type": {"query": "Folder"}}
        )
        self.assertEqual(len(results), 0)

        # Test with changed ``portal_type`` and changed ``Title``.
        results = self.querybuilder._makequery(
            query=query,
            custom_query={
                "Title": {"query": "Test Folder"},
                "portal_type": {"query": "Folder"},
            },
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Test Folder")

    def testQueryBuilderCustomQueryDoNotOverrideValues(self):
        """Test if custom queries do not override values if they are dicts"""
        self.portal.invokeFactory(
            "Document", "collectionstestpage-2", title="Collectionstestpage 2"
        )
        testpage2 = self.portal["collectionstestpage-2"]
        query = [
            {
                "i": "UID",
                "o": "plone.app.querystring.operation.string.is",
                "v": [self.testpage.UID(), testpage2.UID()],
            }
        ]

        results = self.querybuilder._makequery(query=query)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].Title(), "Collectionstestpage")
        self.assertEqual(results[1].Title(), "Collectionstestpage 2")

        # if we add new values to the query, they should not be overwritten
        results = self.querybuilder._makequery(
            query=query, custom_query={"UID": {"not": testpage2.UID()}}
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Collectionstestpage")

        # if we add the same values to the query, they should be overwritten
        results = self.querybuilder._makequery(
            query=query, custom_query={"UID": {"query": testpage2.UID()}}
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Collectionstestpage 2")

        # add simple custom query
        results = self.querybuilder._makequery(
            query=query, custom_query={"UID": testpage2.UID()}
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].Title(), "Collectionstestpage 2")

    def test_query_builder_unknown_sort(self):
        results = self.querybuilder(query=self.query, sort_on="unknown")
        self.assertEqual(len(results), 1)


class TestQuerybuilderResultTypes(unittest.TestCase):
    layer = TEST_PROFILE_PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.request = TestRequest()
        self.querybuilder = getMultiAdapter(
            (self.portal, self.request), name="querybuilderresults"
        )
        self.query = [
            {
                "i": "Title",
                "o": "plone.app.querystring.operation.string.is",
                "v": "Non-existent",
            }
        ]

    def testQueryBuilderEmptyQueryContentListing(self):
        results = self.querybuilder(query={})
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "ContentListing")

    def testQueryBuilderEmptyQueryBrains(self):
        results = self.querybuilder(query={}, brains=True)
        self.assertEqual(len(results), 0)
        self.assertEqual(results, [])

    def testQueryBuilderEmptyQueryBatch(self):
        results = self.querybuilder(query={}, batch=True)
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "BaseBatch")

    def testQueryBuilderNonEmptyQueryContentListing(self):
        results = self.querybuilder(query=self.query)
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "ContentListing")

    def testQueryBuilderNonEmptyQueryBrains(self):
        results = self.querybuilder(query=self.query, brains=True)
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "LazyCat")

    def testQueryBuilderNonEmptyQueryBatch(self):
        results = self.querybuilder(query=self.query, batch=True)
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "BaseBatch")

    def testQueryBuilderNonEmptyContentListingCustomQuery(self):
        results = self.querybuilder(
            query={}, custom_query={"portal_type": "NonExistent"}
        )
        self.assertEqual(len(results), 0)
        self.assertEqual(type(results).__name__, "ContentListing")


class TestConfigurationFetcher(unittest.TestCase):
    layer = TEST_PROFILE_PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.portal.invokeFactory("Folder", "testfolder", title="Test Folder")
        self.folder = self.portal.testfolder

    def testGettingJSONConfiguration(self):
        self.folder.restrictedTraverse("@@querybuilderjsonconfig")()


class TestQuerybuilderDefaultProfile(unittest.TestCase):
    layer = PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.request = TestRequest()
        self.portal.invokeFactory("Folder", "listing", title="Listing")
        listing = self.portal.listing
        listing.invokeFactory("Folder", "section-b", title="Section B")
        listing["section-b"].invokeFactory("Document", "page", title="Page")
        listing.invokeFactory("Document", "about", title="About")
        listing.invokeFactory("Folder", "section-a", title="Section A")
        self.listing = listing

    def querybuilder(self, context):
        return getMultiAdapter((context, self.request), name="querybuilderresults")

    def test_sort_on_path(self):
        query = [
            {
                "i": "path",
                "o": "plone.app.querystring.operation.string.absolutePath",
                "v": "/listing",
            }
        ]
        results = self.querybuilder(self.portal)(
            query=query, sort_on="path", brains=True
        )
        self.assertEqual(
            [brain.getPath() for brain in results],
            [
                "/plone/listing",
                "/plone/listing/about",
                "/plone/listing/section-a",
                "/plone/listing/section-b",
                "/plone/listing/section-b/page",
            ],
        )

    def test_sort_on_path_reverse(self):
        query = [
            {
                "i": "path",
                "o": "plone.app.querystring.operation.string.absolutePath",
                "v": "/listing/section-b",
            }
        ]
        results = self.querybuilder(self.portal)(
            query=query, sort_on="path", sort_order="reverse", brains=True
        )
        self.assertEqual(
            [brain.getPath() for brain in results],
            ["/plone/listing/section-b/page", "/plone/listing/section-b"],
        )

    def test_current_uid(self):
        page = self.listing["section-b"]["page"]
        query = [
            {
                "i": "UID",
                "o": "plone.app.querystring.operation.string.currentUID",
            }
        ]
        results = self.querybuilder(page)(query=query, brains=True)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].UID, page.UID())

        # The same query run on another context finds that context instead
        results = self.querybuilder(self.listing)(query=query, brains=True)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].UID, self.listing.UID())


class TestQuerybuilderNavigationRoot(unittest.TestCase):
    """Queries without a path are limited to the navigation root (#219)."""

    layer = PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    query = [
        {
            "i": "portal_type",
            "o": "plone.app.querystring.operation.selection.any",
            "v": ["Document"],
        }
    ]

    def setUp(self):
        self.portal = self.layer["portal"]
        self.request = TestRequest()
        setRoles(self.portal, TEST_USER_ID, ["Manager"])
        for lang in ("de", "en"):
            self.portal.invokeFactory("Folder", lang)
            alsoProvides(self.portal[lang], INavigationRoot)
            self.portal[lang].invokeFactory("Document", "page-%s" % lang)

    def set_virtual_root(self, obj):
        request = getRequest()
        request.other["VirtualRootPhysicalPath"] = obj.getPhysicalPath()
        self.addCleanup(request.other.pop, "VirtualRootPhysicalPath", None)

    def result_ids(self, context):
        querybuilder = getMultiAdapter(
            (context, self.request), name="querybuilderresults"
        )
        return sorted(item.getId() for item in querybuilder(query=self.query))

    def test_without_virtual_hosting(self):
        self.assertEqual(self.result_ids(self.portal.de), ["page-de"])

    def test_virtual_root_is_portal(self):
        self.set_virtual_root(self.portal)
        self.assertEqual(self.result_ids(self.portal.de), ["page-de"])

    def test_virtual_root_is_navigation_root(self):
        self.set_virtual_root(self.portal.de)
        self.assertEqual(self.result_ids(self.portal.de), ["page-de"])

    def test_virtual_root_is_portal_context_is_portal(self):
        self.set_virtual_root(self.portal)
        self.assertEqual(self.result_ids(self.portal), ["page-de", "page-en"])
