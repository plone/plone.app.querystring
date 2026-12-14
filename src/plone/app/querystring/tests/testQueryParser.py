from DateTime import DateTime
from io import BytesIO
from plone.app.querystring import queryparser
from plone.app.querystring.queryparser import Row
from plone.app.querystring.testing import (
    NOT_INSTALLED_PLONEAPPQUERYSTRING_INTEGRATION_TESTING,
)
from plone.base.interfaces import INavigationRoot
from plone.base.interfaces import IPloneSiteRoot
from plone.registry import field
from plone.registry import Record
from plone.registry import Registry
from plone.registry.interfaces import IRegistry
from plone.uuid.interfaces import ATTRIBUTE_NAME
from plone.uuid.interfaces import IAttributeUUID
from Products.CMFCore.interfaces import ICatalogTool
from Products.CMFCore.interfaces import IMembershipTool
from Products.CMFCore.interfaces import IURLTool
from zope.component import getGlobalSiteManager
from zope.component import getSiteManager
from zope.globalrequest import clearRequest
from zope.globalrequest import setRequest
from zope.interface import implementer
from ZPublisher.HTTPRequest import HTTPRequest
from ZPublisher.HTTPResponse import HTTPResponse

import unittest

MOCK_SITE_ID = "site"


class MockObject:
    def __init__(self, uid, path):
        self.uid = uid
        self.path = path

    def getPath(self):
        return self.path

    def getPhysicalPath(self):
        return self.path.split("/")

    def absolute_url(self):
        return self.path


class MockCatalog:
    def unrestrictedSearchResults(self, query):
        uid = query.get("UID")
        if uid == "00000000000000001":
            return [MockObject(uid="00000000000000001", path="/%s/foo" % MOCK_SITE_ID)]
        raise NotImplementedError

    def indexes(self):
        return [
            "Title",
            "effectiveRange",
            "object_provides",
            "end",
            "Description",
            "is_folderish",
            "getId",
            "start",
            "meta_type",
            "is_default_page",
            "Date",
            "review_state",
            "portal_type",
            "expires",
            "allowedRolesAndUsers",
            "getObjPositionInParent",
            "path",
            "UID",
            "effective",
            "created",
            "Creator",
            "modified",
            "SearchableText",
            "sortable_title",
            "getRawRelatedItems",
            "Subject",
        ]


class MockPortalUrl:
    def getPortalPath(self):
        return "/%s" % MOCK_SITE_ID

    def getPortalObject(self):
        return MockObject(uid="00000000000000000", path="/%s" % MOCK_SITE_ID)


@implementer(INavigationRoot, IPloneSiteRoot)
class MockSite:
    def __init__(self, portal_membership=None):
        sm = getSiteManager()
        self.reference_catalog = MockCatalog()
        self.portal_catalog = MockCatalog()
        sm.registerUtility(self.portal_catalog, ICatalogTool)
        self.portal_membership = portal_membership
        sm.registerUtility(portal_membership, IMembershipTool)
        self.portal_url = MockPortalUrl()
        sm.registerUtility(self.portal_url, IURLTool)

    def getPhysicalPath(self):
        return ["", MOCK_SITE_ID]


@implementer(INavigationRoot)
class MockNavRoot(MockObject):
    pass


@implementer(IAttributeUUID)
class MockUUIDObject(MockObject):
    def __init__(self, uid, path):
        super().__init__(uid, path)
        setattr(self, ATTRIBUTE_NAME, uid)


class MockUser:
    def __init__(self, userid=None, roles=None):
        self.userid = userid or "Anonymous User"
        self.roles = roles or "Anonymous"

    def getId(self):
        return self.userid

    def getRoles(self):
        return self.roles


class MockPortal_membership:
    def __init__(self, user):
        self.user = user

    def getAuthenticatedMember(self):
        return self.user


class TestQueryParserBase(unittest.TestCase):
    layer = NOT_INSTALLED_PLONEAPPQUERYSTRING_INTEGRATION_TESTING

    def setUp(self):
        gsm = getGlobalSiteManager()
        self.registry = Registry()
        gsm.registerUtility(self.registry, IRegistry)
        self.setFunctionForOperation(
            "plone.app.querystring.operation.string.is.operation",
            "plone.app.querystring.queryparser._equal",
        )
        self.setFunctionForOperation(
            "plone.app.querystring.operation.string.path.operation",
            "plone.app.querystring.queryparser._absolutePath",
        )

    def setFunctionForOperation(self, operation, function):
        function_field = field.ASCIILine(title="Operator")
        function_record = Record(function_field)
        function_record.value = function
        self.registry.records[operation] = function_record


class TestQueryParser(TestQueryParserBase):
    def test_empty_range_criteria_are_ignored(self):
        self.registry = queryparser.getUtility(IRegistry)
        context = MockSite()
        title = {
            "i": "Title",
            "o": "plone.app.querystring.operation.string.is",
            "v": "Welcome to Plone",
        }
        for parser, values in (
            ("_lessThan", ""),
            ("_largerThan", ""),
            ("_dateLessThan", ""),
            ("_dateLargerThan", ""),
            ("_intLessThan", ""),
            ("_intLargerThan", ""),
            ("_between", ["", ""]),
        ):
            with self.subTest(parser=parser, values=values):
                self.setFunctionForOperation(
                    "test.range.operation",
                    "plone.app.querystring.queryparser." + parser,
                )
                criterion = {"i": "created", "o": "test.range", "v": values}
                self.assertEqual(queryparser.parseFormquery(context, [criterion]), {})
                for rows in ([title, criterion], [criterion, title]):
                    self.assertEqual(
                        queryparser.parseFormquery(context, rows),
                        {"Title": {"query": "Welcome to Plone"}},
                    )

    def test_between_with_one_empty_bound(self):
        self.registry = queryparser.getUtility(IRegistry)
        self.setFunctionForOperation(
            "test.range.operation", "plone.app.querystring.queryparser._between"
        )
        context = MockSite()
        for values, bound, range_ in (
            (["", "2026/05/04"], "2026/05/04", "max"),
            (["2026/05/04", ""], "2026/05/04", "min"),
            (["", 0], 0, "max"),
            ([0, ""], 0, "min"),
        ):
            with self.subTest(values=values):
                row = Row(index="created", operator="_between", values=values)
                expected = {"created": {"query": bound, "range": range_}}
                self.assertEqual(queryparser._between(context, row), expected)
                self.assertEqual(
                    queryparser.parseFormquery(
                        context, [{"i": "created", "o": "test.range", "v": values}]
                    ),
                    expected,
                )

    def test_empty_range_does_not_replace_valid_range(self):
        self.registry = queryparser.getUtility(IRegistry)
        self.setFunctionForOperation(
            "test.range.operation", "plone.app.querystring.queryparser._lessThan"
        )
        valid = {"i": "created", "o": "test.range", "v": "2026/05/04"}
        empty = dict(valid, v="")
        context = MockSite()
        for rows in ([valid, empty], [empty, valid]):
            self.assertEqual(
                queryparser.parseFormquery(context, rows),
                {"created": {"query": "2026/05/04", "range": "max"}},
            )

    def test_exact_title(self):
        data = {
            "i": "Title",
            "o": "plone.app.querystring.operation.string.is",
            "v": "Welcome to Plone",
        }
        parsed = queryparser.parseFormquery(MockSite(), [data])
        self.assertEqual(parsed, {"Title": {"query": "Welcome to Plone"}})

    def test_sort_on_known(self):
        data = {
            "i": "Title",
            "o": "plone.app.querystring.operation.string.is",
            "v": "Welcome to Plone",
        }
        parsed = queryparser.parseFormquery(
            MockSite(),
            [data],
            sort_on="sortable_title",
            sort_order="reverse",
        )
        self.assertEqual(
            parsed,
            {
                "Title": {"query": "Welcome to Plone"},
                "sort_on": "sortable_title",
                "sort_order": "reverse",
            },
        )

    def test_sort_on_unknown(self):
        data = {
            "i": "Title",
            "o": "plone.app.querystring.operation.string.is",
            "v": "Welcome to Plone",
        }
        parsed = queryparser.parseFormquery(
            MockSite(),
            [data],
            sort_on="unknown",
            sort_order="reverse",
        )
        self.assertEqual(
            parsed,
            {
                "Title": {"query": "Welcome to Plone"},
                "sort_on": "unknown",
                "sort_order": "reverse",
            },
        )

    def test_path_explicit(self):
        data = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/foo",
        }
        parsed = queryparser.parseFormquery(
            MockSite(),
            [data],
        )
        self.assertEqual(parsed, {"path": {"query": ["/%s/foo" % MOCK_SITE_ID]}})

    def test_path_computed(self):
        data = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "00000000000000001",
        }
        parsed = queryparser.parseFormquery(
            MockSite(),
            [data],
        )
        self.assertEqual(parsed, {"path": {"query": ["/%s/foo" % MOCK_SITE_ID]}})

    def test_path_with_depth_computed(self):
        data = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/foo::2",
        }

        parsed = queryparser.parseFormquery(
            MockSite(),
            [data],
        )
        self.assertEqual(
            parsed, {"path": {"query": ["/%s/foo" % MOCK_SITE_ID], "depth": 2}}
        )

    def test_multi_path(self):
        data_1 = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/foo",
        }
        data_2 = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/bar",
        }

        parsed = queryparser.parseFormquery(MockSite(), [data_1, data_2])
        self.assertEqual(
            parsed,
            {"path": {"query": ["/%s/foo" % MOCK_SITE_ID, "/%s/bar" % MOCK_SITE_ID]}},
        )

    def test_multi_path_with_depth_computet(self):
        data_1 = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/foo::2",
        }
        data_2 = {
            "i": "path",
            "o": "plone.app.querystring.operation.string.path",
            "v": "/bar::5",
        }

        parsed = queryparser.parseFormquery(MockSite(), [data_1, data_2])
        self.assertEqual(
            parsed,
            {
                "path": {
                    "query": ["/%s/foo" % MOCK_SITE_ID, "/%s/bar" % MOCK_SITE_ID],
                    "depth": 2,
                }
            },
        )

    def test_merge_ranges(self):
        data = [
            {
                "i": "modified",
                "o": "plone.app.querystring.operation.int.largerThan",
                "v": 10,
            },
            {
                "i": "modified",
                "o": "plone.app.querystring.operation.int.lessThan",
                "v": 20,
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(parsed, {"modified": {"query": [10, 20], "range": "minmax"}})

    def _register_selection_operations(self):
        self.setFunctionForOperation(
            "plone.app.querystring.operation.selection.any.operation",
            "plone.app.querystring.queryparser._equal",
        )
        self.setFunctionForOperation(
            "plone.app.querystring.operation.selection.none.operation",
            "plone.app.querystring.queryparser._excludes",
        )
        self.setFunctionForOperation(
            "plone.app.querystring.operation.int.largerThan.operation",
            "plone.app.querystring.queryparser._largerThan",
        )

    def test_merge_selection_with_exclusion(self):
        # "is" and "is not" on the same index end up in one catalog record
        self._register_selection_operations()
        data = [
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["published", "pending"],
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.none",
                "v": ["pending"],
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(
            parsed,
            {"review_state": {"query": ["published", "pending"], "not": ["pending"]}},
        )

    def test_merge_exclusion_with_selection(self):
        # the same with the exclusion first; a single value becomes a list
        self._register_selection_operations()
        data = [
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.none",
                "v": "pending",
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["published", "pending"],
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(
            parsed,
            {"review_state": {"query": ["published", "pending"], "not": ["pending"]}},
        )

    def test_merge_exclusions(self):
        self._register_selection_operations()
        data = [
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.none",
                "v": ["private"],
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.none",
                "v": "pending",
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(parsed, {"review_state": {"not": ["private", "pending"]}})

    def test_merge_exclusion_with_range(self):
        self._register_selection_operations()
        data = [
            {
                "i": "modified",
                "o": "plone.app.querystring.operation.int.largerThan",
                "v": 10,
            },
            {
                "i": "modified",
                "o": "plone.app.querystring.operation.selection.none",
                "v": [15],
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(
            parsed, {"modified": {"query": 10, "range": "min", "not": [15]}}
        )

    def test_merge_repeated_selection(self):
        # two positive selections on one index match either value
        self._register_selection_operations()
        data = [
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["private"],
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["published", "private"],
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(parsed, {"review_state": {"query": ["private", "published"]}})

    def test_merge_repeated_string_is(self):
        # several "is" rows with a single value each, e.g. items by id
        self.setFunctionForOperation(
            "plone.app.querystring.operation.string.is.operation",
            "plone.app.querystring.queryparser._equal",
        )
        data = [
            {"i": "getId", "o": "plone.app.querystring.operation.string.is", "v": v}
            for v in ("foo", "bar", "baz")
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(parsed, {"getId": {"query": ["foo", "bar", "baz"]}})

    def test_merge_repeated_selection_keeps_exclusion(self):
        self._register_selection_operations()
        data = [
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["private"],
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.none",
                "v": ["pending"],
            },
            {
                "i": "review_state",
                "o": "plone.app.querystring.operation.selection.any",
                "v": "published",
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(
            parsed,
            {"review_state": {"query": ["private", "published"], "not": ["pending"]}},
        )

    def test_selection_all_is_not_merged(self):
        # "matches all of" has its own operator and still overwrites
        self._register_selection_operations()
        self.setFunctionForOperation(
            "plone.app.querystring.operation.selection.all.operation",
            "plone.app.querystring.queryparser._all",
        )
        data = [
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.all",
                "v": ["a", "b"],
            },
            {
                "i": "Subject",
                "o": "plone.app.querystring.operation.selection.any",
                "v": ["c"],
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(parsed, {"Subject": {"query": ["c"]}})
        parsed = queryparser.parseFormquery(MockSite(), data[::-1])
        self.assertEqual(parsed, {"Subject": {"query": ["a", "b"], "operator": "and"}})

    def test_merge_date_operations(self):
        data = [
            {
                "i": "start",
                "o": "plone.app.querystring.operation.date.afterRelativeDate",
                "v": "0",
            },
            {
                "i": "start",
                "o": "plone.app.querystring.operation.date.largerThan",
                "v": "2026/05/04",
            },
        ]
        parsed = queryparser.parseFormquery(MockSite(), data)
        self.assertEqual(
            parsed,
            {
                "start": {
                    "query": [DateTime("2026/05/04"), DateTime().earliestTime()],
                    "range": "min",
                }
            },
        )


class TestQueryGenerators(TestQueryParserBase):
    def test__between(self):
        data = Row(
            index="modified", operator="_between", values=["2009/08/12", "2009/08/14"]
        )
        parsed = queryparser._between(MockSite(), data)
        expected = {
            "modified": {"query": ["2009/08/12", "2009/08/14"], "range": "minmax"}
        }
        self.assertEqual(parsed, expected)

    def test__between_reversed_dates(self):
        data = Row(
            index="modified", operator="_between", values=["2009/08/14", "2009/08/12"]
        )
        parsed = queryparser._between(MockSite(), data)
        expected = {
            "modified": {"query": ["2009/08/12", "2009/08/14"], "range": "minmax"}
        }
        self.assertEqual(parsed, expected)

    def test__between_empty_input(self):
        data = Row(index="modified", operator="_between", values="")
        parsed = queryparser._between(MockSite(), data)
        expected = {}
        self.assertEqual(parsed, expected)

    def test_range_zero_is_preserved(self):
        for parser, range_ in (
            (queryparser._lessThan, "max"),
            (queryparser._largerThan, "min"),
        ):
            with self.subTest(parser=parser):
                row = Row(index="number", operator=parser.__name__, values=0)
                self.assertEqual(
                    parser(MockSite(), row),
                    {"number": {"query": 0, "range": range_}},
                )

    def test__equal(self):
        data = Row(index="modified", operator="_equal", values="2010/03/18")
        parsed = queryparser._equal(MockSite(), data)
        expected = {"modified": {"query": "2010/03/18"}}
        self.assertEqual(parsed, expected)

        data = Row(
            index="modified", operator="_equal", values=["2010/03/18", "2010/03/19"]
        )
        parsed = queryparser._equal(MockSite(), data)
        expected = {"modified": {"query": ["2010/03/18", "2010/03/19"]}}
        self.assertEqual(parsed, expected)

    def test__intEqual(self):
        # int
        data = Row(index="modified", operator="_intEqual", values=20)
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": 20}}
        self.assertEqual(parsed, expected)

        # list of ints
        data = Row(index="modified", operator="_intEqual", values=[20, 21])
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": [20, 21]}}
        self.assertEqual(parsed, expected)

        # bytes
        data = Row(index="modified", operator="_intEqual", values=b"20")
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": 20}}
        self.assertEqual(parsed, expected)

        # list of bytes
        data = Row(index="modified", operator="_intEqual", values=[b"20", b"21"])
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": [20, 21]}}
        self.assertEqual(parsed, expected)

        # text
        data = Row(index="modified", operator="_intEqual", values="20")
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": 20}}
        self.assertEqual(parsed, expected)

        # list of texts
        data = Row(index="modified", operator="_intEqual", values=["20", "21"])
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {"modified": {"query": [20, 21]}}
        self.assertEqual(parsed, expected)

        # bad text
        data = Row(index="modified", operator="_intEqual", values="bad")
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {}
        self.assertEqual(parsed, expected)

        # list of bad text
        data = Row(
            index="modified", operator="_intEqual", values=[b"bad", "text", "values"]
        )
        parsed = queryparser._intEqual(MockSite(), data)
        expected = {}
        self.assertEqual(parsed, expected)

    def test__lessThan(self):
        data = Row(index="modified", operator="_lessThan", values="2010/03/18")
        parsed = queryparser._lessThan(MockSite(), data)
        expected = {"modified": {"query": "2010/03/18", "range": "max"}}
        self.assertEqual(parsed, expected)

    def test__intLessThan(self):
        # int
        data = Row(index="modified", operator="_intLessThan", values=20)
        parsed = queryparser._intLessThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "max"}}
        self.assertEqual(parsed, expected)

        # bytes
        data = Row(index="modified", operator="_intLessThan", values=b"20")
        parsed = queryparser._intLessThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "max"}}
        self.assertEqual(parsed, expected)

        # text
        data = Row(index="modified", operator="_intLessThan", values="20")
        parsed = queryparser._intLessThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "max"}}
        self.assertEqual(parsed, expected)

        # bad value
        data = Row(index="modified", operator="_intLessThan", values="bad")
        parsed = queryparser._intLessThan(MockSite(), data)
        expected = {}
        self.assertEqual(parsed, expected)

    def test__largerThan(self):
        data = Row(index="modified", operator="_largerThan", values="2010/03/18")
        parsed = queryparser._largerThan(MockSite(), data)
        expected = {"modified": {"query": "2010/03/18", "range": "min"}}
        self.assertEqual(parsed, expected)

    def test__intLargerThan(self):
        # int
        data = Row(index="modified", operator="_intLargerThan", values=20)
        parsed = queryparser._intLargerThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "min"}}
        self.assertEqual(parsed, expected)

        # bytes
        data = Row(index="modified", operator="_intLargerThan", values=b"20")
        parsed = queryparser._intLargerThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "min"}}
        self.assertEqual(parsed, expected)

        # text
        data = Row(index="modified", operator="_intLargerThan", values="20")
        parsed = queryparser._intLargerThan(MockSite(), data)
        expected = {"modified": {"query": 20, "range": "min"}}
        self.assertEqual(parsed, expected)

        # bad value
        data = Row(index="modified", operator="_intLargerThan", values="bad")
        parsed = queryparser._intLargerThan(MockSite(), data)
        expected = {}
        self.assertEqual(parsed, expected)

    def test__currentUser(self):
        # Anonymous user
        u = MockUser()
        pm = MockPortal_membership(user=u)
        context = MockSite(portal_membership=pm)
        data = Row(index="Creator", operator="_currentUser", values=None)
        parsed = queryparser._currentUser(context, data)
        expected = {"Creator": {"query": "Anonymous User"}}
        self.assertEqual(parsed, expected)

        # Logged in user 'admin'
        u = MockUser(userid="admin")
        pm = MockPortal_membership(user=u)
        context = MockSite(portal_membership=pm)
        data = Row(index="Creator", operator="_currentUser", values=None)
        parsed = queryparser._currentUser(context, data)
        expected = {"Creator": {"query": "admin"}}
        self.assertEqual(parsed, expected)

    def test__currentUID(self):
        context = MockUUIDObject(uid="00000000000000001", path="/%s/foo" % MOCK_SITE_ID)
        data = Row(index="related_to", operator="_currentUID", values=None)
        parsed = queryparser._currentUID(context, data)
        expected = {"related_to": {"query": "00000000000000001"}}
        self.assertEqual(parsed, expected)

    def test__currentUID_without_uid(self):
        context = MockObject(uid=None, path="/%s/foo" % MOCK_SITE_ID)
        data = Row(index="related_to", operator="_currentUID", values=None)
        parsed = queryparser._currentUID(context, data)
        self.assertEqual(parsed, {})

    def test__showInactive(self):
        # Anonymous user
        u = MockUser()
        pm = MockPortal_membership(user=u)
        context = MockSite(portal_membership=pm)
        data = Row(index="show_inactive", operator="_showInactive", values=["Manager"])
        parsed = queryparser._showInactive(context, data)
        # False is expected since Anonymous doesn't have Manager role
        expected = {"show_inactive": False}
        self.assertEqual(parsed, expected)

        # Logged in user 'admin'
        u = MockUser(userid="admin", roles=("Manager",))
        pm = MockPortal_membership(user=u)
        context = MockSite(portal_membership=pm)
        data = Row(index="show_inactive", operator="_showInactive", values=["Manager"])
        parsed = queryparser._showInactive(context, data)
        # True is expected since Admin should have Manager role
        expected = {"show_inactive": True}
        self.assertEqual(parsed, expected)

    def test__lessThanRelativeDate(self):
        days = 2
        now = DateTime()
        mydate = now + days
        expected_dates = [now.earliestTime(), mydate.latestTime()]
        expected = {"modified": {"query": expected_dates, "range": "minmax"}}
        data = Row(index="modified", operator="_lessThanRelativeDate", values=days)
        parsed = queryparser._lessThanRelativeDate(MockSite(), data)
        self.assertEqual(parsed, expected)

    def test__moreThanRelativeDate(self):
        days = 2
        now = DateTime()
        mydate = now - days
        expected_dates = [mydate.earliestTime(), now.latestTime()]
        expected = {"modified": {"query": expected_dates, "range": "minmax"}}
        data = Row(index="modified", operator="_moreThanRelativeDate", values=days)
        parsed = queryparser._moreThanRelativeDate(MockSite(), data)
        self.assertEqual(parsed, expected)

    def test__beforeRelativeDate(self):
        days = 365
        now = DateTime()
        mydate = now.earliestTime() - days
        expected = {"modified": {"query": mydate, "range": "max"}}
        data = Row(index="modified", operator="_beforeRelativeDate", values=days)
        parsed = queryparser._beforeRelativeDate(MockSite(), data)
        self.assertEqual(parsed, expected)

    def test__afterRelativeDate(self):
        days = 2
        now = DateTime()
        mydate = now.earliestTime() + days
        expected = {"effective": {"query": mydate, "range": "min"}}
        data = Row(index="effective", operator="_afterRelativeDate", values=days)
        parsed = queryparser._afterRelativeDate(MockSite(), data)
        self.assertEqual(parsed, expected)

    def test__today(self):
        now = DateTime()
        expected_dates = [now.earliestTime(), now.latestTime()]
        expected = {"modified": {"query": expected_dates, "range": "minmax"}}
        data = Row(index="modified", operator="_today", values=expected_dates)
        parsed = queryparser._today(MockSite(), data)
        self.assertEqual(parsed, expected)

    def test__path(self):
        # absolute path from plone site root
        data = Row(index="path", operator="_path", values="/news/")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # by uid
        data = Row(index="path", operator="_path", values="00000000000000001")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/foo" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test__navigationPath(self):
        # absolute path from plone site root
        # Search base
        context = MockObject(uid="00000000000000001", path="/%s/foo/bar" % MOCK_SITE_ID)
        # Nav root
        context.__parent__ = MockNavRoot(
            uid="00000000000000002", path="/%s/foo" % MOCK_SITE_ID
        )
        # Plone root
        context.__parent__.__parent__ = MockSite()
        # Zope root
        context.__parent__.__parent__.__parent__ = MockObject(
            uid="00000000000000004", path="/"
        )

        data = Row(index="path", operator="_navigationPath", values="/bar/")
        parsed = queryparser._navigationPath(context, data)
        expected = {"path": {"query": ["/%s/foo/bar/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test__relativePath(self):
        # build test navtree
        context = MockObject(
            uid="00000000000000001", path="/%s/bar/fizz" % MOCK_SITE_ID
        )
        context.__parent__ = MockObject(
            uid="00000000000000002", path="/%s/bar" % MOCK_SITE_ID
        )
        # Plone root
        context.__parent__.__parent__ = MockSite()
        # Zope root
        context.__parent__.__parent__.__parent__ = MockObject(
            uid="00000000000000004", path="/"
        )
        # ploneroot sub folder
        context.__parent__.__parent__.ham = MockObject(
            uid="00000000000000005", path="/%s/ham" % MOCK_SITE_ID
        )
        # collection subfolder
        context.__parent__.egg = MockObject(
            uid="00000000000000006", path="/%s/bar/egg" % MOCK_SITE_ID
        )

        # show my siblings
        data = Row(index="path", operator="_relativePath", values="..")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s/bar" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # walk upwards
        data = Row(index="path", operator="_relativePath", values="../../")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # if you walk beyond INavigatinRoot it should stop and return
        data = Row(index="path", operator="_relativePath", values="../../../")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # reach a subfolder on Plone root
        data = Row(index="path", operator="_relativePath", values="../../ham")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s/ham" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # reach a subfolder on parent of collection
        data = Row(index="path", operator="_relativePath", values="../egg")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s/bar/egg" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

        # relative path with depth
        data = Row(index="path", operator="_relativePath", values="..::2")
        parsed = queryparser._relativePath(context, data)
        expected = {"path": {"query": ["/%s/bar" % MOCK_SITE_ID], "depth": 2}}
        self.assertEqual(parsed, expected)

    def test_getPathByUID(self):
        actual = queryparser.getPathByUID(MockSite(), "00000000000000001")
        self.assertEqual(actual, "/site/foo")

    def test_objStartsWithSiteId(self):
        data = Row(index="path", operator="_path", values=f"/{MOCK_SITE_ID}-news/")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": [f"/{MOCK_SITE_ID}/{MOCK_SITE_ID}-news/"]}}
        self.assertEqual(parsed, expected)


def make_virtual_host_request(virtual_root_path, vh_segments=()):
    """Request as prepared by the Virtual Host Monster.

    ``virtual_root_path`` is the physical path of the VirtualHostRoot,
    ``vh_segments`` are the ``_vh_`` path segments (inside-out hosting).
    """
    environ = {
        "SERVER_NAME": "example.org",
        "SERVER_PORT": "80",
        "REQUEST_METHOD": "GET",
    }
    request = HTTPRequest(BytesIO(), environ, HTTPResponse())
    request.other["VirtualRootPhysicalPath"] = tuple(virtual_root_path.split("/"))
    request._script[:] = list(vh_segments)
    return request


class TestVirtualHostingPaths(TestQueryParserBase):
    def setUpRequest(self, virtual_root_path, vh_segments=()):
        setRequest(make_virtual_host_request(virtual_root_path, vh_segments))
        self.addCleanup(clearRequest)

    def navigation_context(self):
        # /site/foo is a navigation root, the context is /site/foo/bar
        context = MockObject(uid="00000000000000001", path="/%s/foo/bar" % MOCK_SITE_ID)
        context.__parent__ = MockNavRoot(
            uid="00000000000000002", path="/%s/foo" % MOCK_SITE_ID
        )
        context.__parent__.__parent__ = MockSite()
        return context

    def test_virtual_root_is_portal(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_absolutePath", values="/news/")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_is_subfolder(self):
        self.setUpRequest("/%s/foo" % MOCK_SITE_ID)
        data = Row(index="path", operator="_absolutePath", values="/bar::1")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/foo/bar" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_is_navigation_root(self):
        self.setUpRequest("/%s/foo" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/bar/")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/bar/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_navigation_root_below_virtual_root(self):
        # The client sends the path relative to the virtual root, which
        # already contains the navigation root. It must not be added twice.
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/foo/bar::1")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/bar" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)

    def test_navigation_path_stays_in_navigation_root(self):
        # outside the navigation root: relative to the navigation root
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/news")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_navigation_path_root_is_navigation_root(self):
        # added by the navigation root query modifier
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_navigation_path_root_with_depth(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/::1")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)

    def test_navigation_path_url_of_navigation_root(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/foo")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_navigation_path_sibling_with_same_prefix(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_navigationPath", values="/foobar")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/foobar" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_absolute_path_may_leave_navigation_root(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(index="path", operator="_absolutePath", values="/news")
        parsed = queryparser._absolutePath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_inside_out_hosting(self):
        self.setUpRequest("/%s" % MOCK_SITE_ID, vh_segments=["cms"])
        data = Row(index="path", operator="_absolutePath", values="/cms/news")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_inside_out_hosting_path_outside_virtual_host(self):
        # A path not matching the _vh_ segments falls back to the portal path.
        self.setUpRequest("/%s" % MOCK_SITE_ID, vh_segments=["cms"])
        data = Row(index="path", operator="_absolutePath", values="/other/news")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/other/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_physical_path(self):
        # Physical paths are kept, the virtual root must not be added.
        self.setUpRequest("/%s" % MOCK_SITE_ID)
        data = Row(
            index="path", operator="_absolutePath", values="/%s/news" % MOCK_SITE_ID
        )
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_above_portal(self):
        # VirtualHostRoot is the Zope root, the site is reachable as /site.
        # Clients like folder_contents send paths relative to the portal;
        # they are no physical paths although physicalPathFromURL returns
        # them unchanged.
        self.setUpRequest("")
        data = Row(index="path", operator="_absolutePath", values="/news::1")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_above_portal_site_root(self):
        self.setUpRequest("")
        data = Row(index="path", operator="_absolutePath", values="/::1")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_above_portal_navigation_path(self):
        self.setUpRequest("")
        data = Row(index="path", operator="_navigationPath", values="/bar/")
        parsed = queryparser._navigationPath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo/bar/" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_virtual_root_above_portal_physical_path(self):
        self.setUpRequest("")
        data = Row(
            index="path", operator="_absolutePath", values="/%s/news" % MOCK_SITE_ID
        )
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/news" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_uid(self):
        self.setUpRequest("/%s/foo" % MOCK_SITE_ID)
        data = Row(index="path", operator="_absolutePath", values="00000000000000001")
        parsed = queryparser._absolutePath(MockSite(), data)
        expected = {"path": {"query": ["/%s/foo" % MOCK_SITE_ID]}}
        self.assertEqual(parsed, expected)

    def test_relative_path(self):
        self.setUpRequest("/%s/foo" % MOCK_SITE_ID)
        data = Row(index="path", operator="_relativePath", values="..::1")
        parsed = queryparser._relativePath(self.navigation_context(), data)
        expected = {"path": {"query": ["/%s/foo" % MOCK_SITE_ID], "depth": 1}}
        self.assertEqual(parsed, expected)
