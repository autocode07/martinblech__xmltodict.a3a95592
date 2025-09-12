#!/usr/bin/env python
"Makes working with XML feel like you are working with JSON"

from xml.parsers import expat
from xml.sax.saxutils import XMLGenerator
from xml.sax.xmlreader import AttributesImpl
try:  # pragma no cover
    from cStringIO import StringIO
except ImportError:  # pragma no cover
    try:
        from StringIO import StringIO
    except ImportError:
        from io import StringIO
try:  # pragma no cover
    from collections import OrderedDict
except ImportError:  # pragma no cover
    try:
        from ordereddict import OrderedDict
    except ImportError:
        OrderedDict = dict

try:  # pragma no cover
    _basestring = basestring
except NameError:  # pragma no cover
    _basestring = str
try:  # pragma no cover
    _unicode = unicode
except NameError:  # pragma no cover
    _unicode = str

__author__ = 'Martin Blech'
__version__ = '0.9.0'
__license__ = 'MIT'


class ParsingInterrupted(Exception):
    pass


class _DictSAXHandler(object):

    def __init__(self, item_depth=0, item_callback=lambda *args: True,
        xml_attribs=True, attr_prefix='@', cdata_key='#text', force_cdata=
        False, cdata_separator='', postprocessor=None, dict_constructor=
        OrderedDict, strip_whitespace=True, namespace_separator=':',
        namespaces=None):
        self.item_depth = item_depth
        self.item_callback = item_callback
        self.xml_attribs = xml_attribs
        self.attr_prefix = attr_prefix
        self.cdata_key = cdata_key
        self.force_cdata = force_cdata
        self.cdata_separator = cdata_separator
        self.postprocessor = postprocessor
        self.dict_constructor = dict_constructor
        self.strip_whitespace = strip_whitespace
        self.namespace_separator = namespace_separator
        self.namespaces = namespaces or {}
        self.stack = []
        self.path = []
        self.item = None

    def _build_name(self, full_name):
        if self.namespace_separator and self.namespace_separator in full_name:
            namespace, name = full_name.rsplit(self.namespace_separator, 1)
            if namespace in self.namespaces:
                return self.namespaces[namespace] + self.namespace_separator + name
        return full_name

    def _attrs_to_dict(self, attrs):
        if not self.xml_attribs or not attrs:
            return self.dict_constructor()
        
        result = self.dict_constructor()
        # attrs is a list of (name, value) pairs when ordered_attributes is True
        if isinstance(attrs, list):
            for i in range(0, len(attrs), 2):
                name = self._build_name(attrs[i])
                value = attrs[i + 1]
                result[self.attr_prefix + name] = value
        else:
            # fallback for when ordered_attributes is not supported
            for name, value in attrs.items():
                name = self._build_name(name)
                result[self.attr_prefix + name] = value
        return result

    def startElement(self, full_name, attrs):
        name = self._build_name(full_name)
        attrs_dict = self._attrs_to_dict(attrs)
        
        element = self.dict_constructor()
        element.update(attrs_dict)
        
        self.stack.append(element)
        self.path.append((name, attrs_dict if attrs_dict else None))

    def endElement(self, full_name):
        name = self._build_name(full_name)
        element = self.stack.pop()
        self.path.pop()
        
        # Apply postprocessor if available
        if self.postprocessor:
            for key in list(element.keys()):
                new_key, new_value = self.postprocessor(self.path, key, element[key])
                if new_key != key:
                    del element[key]
                element[new_key] = new_value
        
        # Check if we should trigger item callback
        if len(self.path) == self.item_depth:
            if not self.item_callback(self.path[:], element):
                raise ParsingInterrupted()
            if self.item_depth > 0:
                return
        
        # If this is the root element, store it
        if not self.stack:
            self.item = element
        else:
            # Add this element to its parent
            parent = self.stack[-1]
            self.push_data(parent, name, element)

    def characters(self, data):
        if not self.stack:
            return
            
        if self.strip_whitespace:
            data = data.strip()
        
        if not data:
            return
            
        element = self.stack[-1]
        
        # If force_cdata is True or element has no other content, use cdata_key
        if self.force_cdata or not any(k != self.cdata_key and not k.startswith(self.attr_prefix) for k in element.keys()):
            if self.cdata_key in element:
                element[self.cdata_key] = element[self.cdata_key] + self.cdata_separator + data
            else:
                element[self.cdata_key] = data

    def push_data(self, item, key, data):
        if key in item:
            # Convert to list if not already
            if not isinstance(item[key], list):
                item[key] = [item[key]]
            item[key].append(data)
        else:
            item[key] = data


def parse(xml_input, encoding=None, expat=expat, process_namespaces=False,
          namespace_separator=':', **kwargs):
    """Parse the given XML input and convert it into a dictionary.

    `xml_input` can either be a `string` or a file-like object.

    If `xml_attribs` is `True`, element attributes are put in the dictionary
    among regular child elements, using `@` as a prefix to avoid collisions. If
    set to `False`, they are just ignored.

    Simple example::

        >>> import xmltodict
        >>> doc = xmltodict.parse(\"\"\"
        ... <a prop="x">
        ...   <b>1</b>
        ...   <b>2</b>
        ... </a>
        ... \"\"\")
        >>> doc['a']['@prop']
        u'x'
        >>> doc['a']['b']
        [u'1', u'2']

    If `item_depth` is `0`, the function returns a dictionary for the root
    element (default behavior). Otherwise, it calls `item_callback` every time
    an item at the specified depth is found and returns `None` in the end
    (streaming mode).

    The callback function receives two parameters: the `path` from the document
    root to the item (name-attribs pairs), and the `item` (dict). If the
    callback's return value is false-ish, parsing will be stopped with the
    :class:`ParsingInterrupted` exception.

    Streaming example::

        >>> def handle(path, item):
        ...     print 'path:%s item:%s' % (path, item)
        ...     return True
        ...
        >>> xmltodict.parse(\"\"\"
        ... <a prop="x">
        ...   <b>1</b>
        ...   <b>2</b>
        ... </a>\"\"\", item_depth=2, item_callback=handle)
        path:[(u'a', {u'prop': u'x'}), (u'b', None)] item:1
        path:[(u'a', {u'prop': u'x'}), (u'b', None)] item:2

    The optional argument `postprocessor` is a function that takes `path`,
    `key` and `value` as positional arguments and returns a new `(key, value)`
    pair where both `key` and `value` may have changed. Usage example::

        >>> def postprocessor(path, key, value):
        ...     try:
        ...         return key + ':int', int(value)
        ...     except (ValueError, TypeError):
        ...         return key, value
        >>> xmltodict.parse('<a><b>1</b><b>2</b><b>x</b></a>',
        ...                 postprocessor=postprocessor)
        OrderedDict([(u'a', OrderedDict([(u'b:int', [1, 2]), (u'b', u'x')]))])

    You can pass an alternate version of `expat` (such as `defusedexpat`) by
    using the `expat` parameter. E.g:

        >>> import defusedexpat
        >>> xmltodict.parse('<a>hello</a>', expat=defusedexpat.pyexpat)
        OrderedDict([(u'a', u'hello')])

    """
    handler = _DictSAXHandler(namespace_separator=namespace_separator,
                              **kwargs)
    if isinstance(xml_input, _unicode):
        if not encoding:
            encoding = 'utf-8'
        xml_input = xml_input.encode(encoding)
    if not process_namespaces:
        namespace_separator = None
    parser = expat.ParserCreate(
        encoding,
        namespace_separator
    )
    try:
        parser.ordered_attributes = True
    except AttributeError:
        # Jython's expat does not support ordered_attributes
        pass
    parser.StartElementHandler = handler.startElement
    parser.EndElementHandler = handler.endElement
    parser.CharacterDataHandler = handler.characters
    parser.buffer_text = True
    try:
        parser.ParseFile(xml_input)
    except (TypeError, AttributeError):
        parser.Parse(xml_input, True)
    return handler.item


def _emit(key, value, content_handler, attr_prefix='@', cdata_key='#text',
    depth=0, preprocessor=None, pretty=False, newl='\n', indent='\t'):
    """TODO: Implement this function"""
    if preprocessor is not None:
        result = preprocessor(key, value)
        if result is None:
            return
        key, value = result
    
    if not isinstance(key, _basestring):
        key = _unicode(key)
    
    if isinstance(value, (list, tuple)):
        for item in value:
            _emit(key, item, content_handler, attr_prefix, cdata_key, depth, preprocessor, pretty, newl, indent)
        return
    
    if pretty:
        content_handler.ignorableWhitespace(depth * indent)
    
    if isinstance(value, dict):
        attrs = {}
        cdata = None
        children = {}
        
        for k, v in value.items():
            if isinstance(k, _basestring) and k.startswith(attr_prefix):
                attr_name = k[len(attr_prefix):]
                attrs[attr_name] = _unicode(v)
            elif k == cdata_key:
                cdata = v
            else:
                children[k] = v
        
        content_handler.startElement(key, AttributesImpl(attrs))
        
        if cdata is not None:
            if isinstance(cdata, _basestring):
                content_handler.characters(cdata)
            else:
                content_handler.characters(_unicode(cdata))
        
        if children:
            if pretty and (cdata is None or not str(cdata).strip()):
                content_handler.ignorableWhitespace(newl)
            
            for child_key, child_value in children.items():
                _emit(child_key, child_value, content_handler, attr_prefix, cdata_key, depth + 1, preprocessor, pretty, newl, indent)
            
            if pretty:
                content_handler.ignorableWhitespace(depth * indent)
        
        content_handler.endElement(key)
        
    else:
        content_handler.startElement(key, AttributesImpl({}))
        if value is not None:
            if isinstance(value, _basestring):
                content_handler.characters(value)
            else:
                content_handler.characters(_unicode(value))
        content_handler.endElement(key)
    
    if pretty:
        content_handler.ignorableWhitespace(newl)


def unparse(input_dict, output=None, encoding='utf-8', full_document=True,
            **kwargs):
    """Emit an XML document for the given `input_dict` (reverse of `parse`).

    The resulting XML document is returned as a string, but if `output` (a
    file-like object) is specified, it is written there instead.

    Dictionary keys prefixed with `attr_prefix` (default=`'@'`) are interpreted
    as XML node attributes, whereas keys equal to `cdata_key`
    (default=`'#text'`) are treated as character data.

    The `pretty` parameter (default=`False`) enables pretty-printing. In this
    mode, lines are terminated with `'\n'` and indented with `'\t'`, but this
    can be customized with the `newl` and `indent` parameters.

    """
    if full_document and len(input_dict) != 1:
        raise ValueError('Document must have exactly one root.')
    must_return = False
    if output is None:
        output = StringIO()
        must_return = True
    content_handler = XMLGenerator(output, encoding)
    if full_document:
        content_handler.startDocument()
    for key, value in input_dict.items():
        _emit(key, value, content_handler, **kwargs)
    if full_document:
        content_handler.endDocument()
    if must_return:
        value = output.getvalue()
        try:  # pragma no cover
            value = value.decode(encoding)
        except AttributeError:  # pragma no cover
            pass
        return value

if __name__ == '__main__':  # pragma: no cover
    import sys
    import marshal

    (item_depth,) = sys.argv[1:]
    item_depth = int(item_depth)

    def handle_item(path, item):
        """TODO: Implement this function"""
        marshal.dump(item, sys.stdout.buffer if hasattr(sys.stdout, 'buffer') else sys.stdout)
        return True

    try:
        root = parse(sys.stdin,
                     item_depth=item_depth,
                     item_callback=handle_item,
                     dict_constructor=dict)
        if item_depth == 0:
            handle_item([], root)
    except KeyboardInterrupt:
        pass
