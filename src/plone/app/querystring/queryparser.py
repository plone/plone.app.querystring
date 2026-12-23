from .interfaces import IParsedQueryIndexModifier
from Acquisition import aq_parent
from collections import namedtuple
from DateTime import DateTime
from DateTime.interfaces import DateTimeError
from plone.base.interfaces import IPloneSiteRoot
from plone.base.navigationroot import get_navigation_root
from plone.base.utils import base_hasattr
from plone.registry.interfaces import IRegistry
from plone.uuid.interfaces import IUUID
from Products.CMFCore.utils import getToolByName
from zope.component import getUtilitiesFor
from zope.component import getUtility
from zope.dottedname.resolve import resolve
from zope.globalrequest import getRequest

Row = namedtuple("Row", ["index", "operator", "values"])
PATH_INDICES = {"path"}


def parseFormquery(context, formquery, sort_on=None, sort_order=None):
    if not formquery:
        return {}
    reg = getUtility(IRegistry)

    # Make sure the things in formquery are dictionaries
    formquery = map(dict, formquery)

    query = {}
    for row in formquery:
        operator = row.get("o", None)
        function_path = reg["%s.operation" % operator]

        # The functions expect this pattern of object, so lets give it to
        # them in a named tuple instead of jamming things onto the request
        row = Row(
            index=row.get("i", None), operator=function_path, values=row.get("v", None)
        )

        parser = resolve(row.operator)
        kwargs = parser(context, row)

        # Special path handling - since multipath queries are possible
        path_index = PATH_INDICES & set(kwargs)
        if len(path_index) == 1:
            path_index = list(path_index)[0]
            if path_index in query:
                query[path_index]["query"].extend(kwargs[path_index]["query"])
            else:
                query.update(kwargs)
            continue
        elif len(path_index) > 1:
            raise IndexError("Too many path indices in one row.")

        for index, value in kwargs.items():
            existing = query.get(index)
            # Merge exclusions ("is not") with the other criteria on the same
            # index: the catalog takes "query" and "not" in one record
            if isinstance(value, dict) and isinstance(existing, dict):
                if set(value) == {"not"}:
                    existing["not"] = _as_list(existing.get("not")) + _as_list(
                        value["not"]
                    )
                    continue
                if set(existing) == {"not"} and "not" not in value:
                    value = dict(value, **{"not": _as_list(existing["not"])})
                    query[index] = value
                    continue
            # Merge range queries on the same index
            if isinstance(value, dict) and "range" in value:
                if isinstance(existing, dict) and "range" in existing:
                    existing_query = existing["query"]
                    if not isinstance(existing_query, list):
                        existing_query = [existing_query]
                    new_query = value["query"]
                    if not isinstance(new_query, list):
                        new_query = [new_query]
                    existing["query"] = sorted(existing_query + new_query)
                    if (existing["range"] == "min" and value["range"] == "max") or (
                        existing["range"] == "max" and value["range"] == "min"
                    ):
                        existing["range"] = "minmax"
                    continue
            # Other cases: simply overwrite the query for the index
            query[index] = value

    # Add sorting (sort_on and sort_order) to the query
    if sort_on:
        query["sort_on"] = sort_on
        if sort_order:
            query["sort_order"] = sort_order
    return query


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def parseAndModifyFormquery(context, query, sort_on=None, sort_order=None):
    parsedquery = parseFormquery(context, query, sort_on, sort_order)

    index_modifiers = getUtilitiesFor(IParsedQueryIndexModifier)
    for name, modifier in index_modifiers:
        if name in parsedquery:
            new_name, query = modifier(parsedquery[name])
            parsedquery[name] = query
            # if a new index name has been returned, we need to replace
            # the native ones
            if name != new_name:
                del parsedquery[name]
                parsedquery[new_name] = query

    return parsedquery


# Query operators


def _contains(context, row):
    return _equal(context, row)


def _excludes(context, row):
    if not _isTerms(row.values):
        return {}
    return {row.index: {"not": row.values}}


def _equal(context, row):
    if not _isTerms(row.values):
        return {}
    return {row.index: {"query": row.values}}


def _all(context, row):
    if not _isTerms(row.values):
        return {}
    return {row.index: {"query": row.values, "operator": "and"}}


def _intEqual(context, row):
    values = None
    if type(row.values) is list:
        try:
            values = [int(v) for v in row.values]
        except (ValueError, TypeError, AttributeError):
            pass
    else:
        try:
            values = int(row.values)
        except (ValueError, TypeError, AttributeError):
            pass
    if values is None:
        return {}
    return {row.index: {"query": values}}


def _isTrue(context, row):
    return {row.index: {"query": True}}


def _isFalse(context, row):
    return {row.index: {"query": False}}


def _between(context, row):
    if not row.values:
        return {}
    val = row.values
    if val[0] == "":
        return _lessThan(context, row._replace(values=val[1]))
    if val[1] == "":
        return _largerThan(context, row._replace(values=val[0]))

    tmp = {
        row.index: {
            "query": sorted(val),
            "range": "minmax",
        },
    }
    return tmp


def _dateBetween(context, row):
    if not isinstance(row.values, (list, tuple)) or len(row.values) < 2:
        return {}
    try:
        start_date = DateTime(row.values[0])
    except DateTimeError:
        start_date = DateTime(0)
    try:
        end_date = DateTime(row.values[1])
    except DateTimeError:
        end_date = DateTime()
    row = Row(index=row.index, operator=row.operator, values=(start_date, end_date))
    return _between(context, row)


def _largerThan(context, row):
    if row.values == "":
        return {}
    tmp = {
        row.index: {
            "query": row.values,
            "range": "min",
        },
    }
    return tmp


def _intLargerThan(context, row):
    try:
        value = int(row.values)
    except (ValueError, TypeError, AttributeError):
        return {}
    return {
        row.index: {
            "query": value,
            "range": "min",
        },
    }


def _dateLargerThan(context, row):
    try:
        value = DateTime(row.values)
    except (DateTimeError, TypeError, AttributeError):
        return {}
    return {
        row.index: {
            "query": value,
            "range": "min",
        },
    }


def _lessThan(context, row):
    if row.values == "":
        return {}
    tmp = {
        row.index: {
            "query": row.values,
            "range": "max",
        },
    }
    return tmp


def _intLessThan(context, row):
    try:
        value = int(row.values)
    except (ValueError, TypeError, AttributeError):
        return {}
    return {
        row.index: {
            "query": value,
            "range": "max",
        },
    }


def _dateLessThan(context, row):
    try:
        value = DateTime(row.values)
    except (DateTimeError, TypeError, AttributeError):
        return {}
    return {
        row.index: {
            "query": value,
            "range": "max",
        },
    }


def _currentUser(context, row):
    """Current user lookup"""
    mt = getToolByName(context, "portal_membership")
    user = mt.getAuthenticatedMember()
    return {row.index: {"query": user.getId()}}


def _currentUID(context, row):
    """Current item UID lookup"""
    uid = IUUID(context, None)
    if not uid:
        return {}
    return {row.index: {"query": uid}}


def _showInactive(context, row):
    """Current user roles lookup in order to determine whether user should
    be allowed to view inactive content
    """
    mt = getToolByName(context, "portal_membership")
    user = mt.getAuthenticatedMember()
    value = False
    user_roles = user.getRoles()
    row_values = row.values
    if row_values and isinstance(row_values, (list, tuple, str)):
        for role in user_roles:
            if role in row_values:
                value = True
                break
    return {row.index: value}


def _lessThanRelativeDate(context, row):
    """ "Between now and N days from now." """
    # INFO: Values is the number of days
    try:
        values = int(row.values)
    except (ValueError, TypeError):
        values = 0
    now = DateTime()
    start_date = now.earliestTime()
    end_date = now + values
    end_date = end_date.latestTime()
    row = Row(index=row.index, operator=row.operator, values=(start_date, end_date))
    return _between(context, row)


def _moreThanRelativeDate(context, row):
    """ "Between now and N days ago." """
    # INFO: Values is the number of days
    try:
        values = int(row.values)
    except (ValueError, TypeError):
        values = 0
    now = DateTime()
    start_date = now - values
    start_date = start_date.earliestTime()
    end_date = now.latestTime()
    row = Row(index=row.index, operator=row.operator, values=(start_date, end_date))
    return _between(context, row)


def _betweenDates(context, row):
    if not isinstance(row.values, (list, tuple)) or len(row.values) < 2:
        return {}
    try:
        start_date = DateTime(row.values[0])
    except DateTimeError:
        start_date = DateTime(0)
    try:
        end_date = DateTime(row.values[1])
    except DateTimeError:
        row = Row(index=row.index, operator=row.operator, values=start_date)
        return _largerThan(context, row)
    else:
        row = Row(index=row.index, operator=row.operator, values=(start_date, end_date))

        return _between(context, row)


def _today(context, row):
    now = DateTime()
    start_date = now.earliestTime()
    end_date = now.latestTime()
    row = Row(index=row.index, operator=row.operator, values=(start_date, end_date))
    return _between(context, row)


def _afterToday(context, row):
    row = Row(index=row.index, operator=row.operator, values=DateTime())
    return _largerThan(context, row)


def _beforeToday(context, row):
    row = Row(index=row.index, operator=row.operator, values=DateTime())
    return _lessThan(context, row)


def _beforeRelativeDate(context, row):
    try:
        values = int(row.values)
    except (ValueError, TypeError):
        values = 0
    row = Row(
        index=row.index,
        operator=row.operator,
        values=DateTime().earliestTime() - values,
    )
    return _lessThan(context, row)


def _afterRelativeDate(context, row):
    try:
        values = int(row.values)
    except (ValueError, TypeError):
        values = 0
    row = Row(
        index=row.index,
        operator=row.operator,
        values=DateTime().earliestTime() + values,
    )
    return _largerThan(context, row)


def _pathByRoot(root, context, row, strict=False):
    values = row.values
    if not isinstance(values, str):
        return {}
    depth = None
    if "::" in values:
        values, _depth = values.split("::", 1)
        try:
            depth = int(_depth)
        except ValueError:
            pass
    if "/" not in values:
        # It must be a UID
        values = getPathByUID(context, values)
    physical_path = _virtualPathToPhysicalPath(context, values)
    if strict and physical_path is not None and not _isInside(physical_path, root):
        # outside the root: the path is relative to the root
        physical_path = None
    if physical_path is not None:
        values = physical_path
    elif not values.startswith(root + "/") and values != root:
        # take care of absolute paths without root
        values = root + values
    query = {}
    if depth is not None:
        query["depth"] = depth
        # when a depth value is specified, a trailing slash matters on the
        # query
        values = values.rstrip("/")
    query["query"] = [values]
    return {row.index: query}


def _absolutePath(context, row):
    portal_url = getToolByName(context, "portal_url")
    portal = portal_url.getPortalObject()
    root = "/".join(portal.getPhysicalPath())
    return _pathByRoot(root, context, row)


def _navigationPath(context, row):
    # never leave the navigation root, "/" is the navigation root itself
    return _pathByRoot(get_navigation_root(context), context, row, strict=True)


def _relativePath(context, row):
    # Walk through the tree
    obj = context
    values = row.values
    if not isinstance(values, str):
        return {}
    depthstr = ""
    if "::" in values:
        values, _depth = values.split("::", 1)
        depthstr = "::%s" % _depth
    for x in [r for r in values.split("/") if r]:
        if x == "..":
            if IPloneSiteRoot.providedBy(obj):
                break
            parent = aq_parent(obj)
            if parent:
                obj = parent
        else:
            if base_hasattr(obj, x):
                child = getattr(obj, x, None)
                if child and base_hasattr(child, "getPhysicalPath"):
                    obj = child

    row = Row(
        index=row.index,
        operator=row.operator,
        values="/".join(obj.getPhysicalPath()) + depthstr,
    )

    return _absolutePath(context, row)


def _referenceIs(context, row):
    # could come in as UID or path

    values = row.values

    if not values or not isinstance(values, str):
        return {}

    # clear possible depth string
    values = values.split("::")[0]

    if "/" not in values:
        return {row.index: values}

    pquery = _absolutePath(context, row)
    if not pquery:
        return {}
    # use resolved path here...
    path = pquery[row.index]["query"]

    portal_url = getToolByName(context, "portal_url")
    portal = portal_url.getPortalObject()

    if isinstance(path, list):
        path = path[0]

    obj = portal.restrictedTraverse(str(path), None)
    if obj is None:
        return {}

    return {row.index: IUUID(obj)}


# Helper functions


def _isTerm(value):
    try:
        hash(value)
    except TypeError:
        return False
    return True


def _isTerms(values):
    """Can the catalog look up these values: a term or a list of terms?

    Not an object, or a list with lists in it: ZCatalog raises a TypeError
    (unhashable type) for those.
    """
    if isinstance(values, (list, tuple)):
        return all(_isTerm(value) for value in values)
    return _isTerm(values)


def _isInside(path, root):
    path = path.rstrip("/")
    root = root.rstrip("/")
    return path == root or path.startswith(root + "/")


def _virtualPathToPhysicalPath(context, path):
    """Translate a path relative to the virtual hosting root into a physical path.

    Behind a Virtual Host Monster clients only know the URL path of an object,
    which is relative to the virtual root (and may contain ``_vh_`` segments).
    The path index needs the physical path.

    Returns None if no virtual hosting is active, if the path is already a
    physical path of the portal, if it does not fit into the virtual
    hosting context or if the translated path lies outside the portal.
    """
    if not path.startswith("/"):
        return None
    request = getRequest()
    if request is None or not request.get("VirtualRootPhysicalPath"):
        return None
    portal_path = getToolByName(context, "portal_url").getPortalPath()
    if path == portal_path or path.startswith(portal_path + "/"):
        return None
    try:
        physical_path = "/".join(request.physicalPathFromURL(path))
    except ValueError:
        return None
    if physical_path != portal_path and not physical_path.startswith(portal_path + "/"):
        # The virtual root is above the portal (e.g. the Zope root, the site
        # is reachable as /Plone): the path is relative to the portal.
        return None
    if path.endswith("/") and not physical_path.endswith("/"):
        # physicalPathFromURL drops it, keep the path as given
        physical_path += "/"
    return physical_path


def getPathByUID(context, uid):
    """Returns the path of an object specified by UID"""
    catalog = getToolByName(context, "portal_catalog")
    brains = catalog.unrestrictedSearchResults(dict(UID=uid))
    if brains:
        return brains[0].getPath()
    return ""
