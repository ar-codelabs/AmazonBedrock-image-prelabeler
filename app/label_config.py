"""Editable Label Studio vocabulary. XML is data, never executed."""
from pathlib import Path
import re
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_XML = Path(__file__).resolve().parent.parent / 'config' / 'label-studio.default.xml'

class Label(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str = Field(default='#22d3ee', pattern=r'^#[0-9a-fA-F]{6}$')
    description: str = Field(default='', max_length=2000)

    @field_validator('name')
    @classmethod
    def name_valid(cls, value):
        value = value.strip()
        if not value or any(ord(c) < 32 for c in value):
            raise ValueError('Label names cannot be empty or contain control characters.')
        return value

class LabelConfig(BaseModel):
    labels: list[Label] = Field(min_length=1, max_length=100)
    xml: str = Field(max_length=50000)
    from_name: str = Field(default='objects', pattern=r'^[A-Za-z_][A-Za-z0-9_-]*$')
    to_name: str = Field(default='image', pattern=r'^[A-Za-z_][A-Za-z0-9_-]*$')
    image_key: str = Field(default='image', pattern=r'^[A-Za-z_][A-Za-z0-9_]*$')

    @model_validator(mode='after')
    def unique(self):
        names=[v.name for v in self.labels]
        if len(names)!=len(set(names)):
            raise ValueError('Duplicate label names are not allowed.')
        return self

class XMLInput(BaseModel):
    xml: str = Field(min_length=1, max_length=50000)


def xml_tree(text):
    if re.search(r'<!\s*(DOCTYPE|ENTITY)', text, re.I):
        raise ValueError('XML containing DOCTYPE / ENTITY declarations is not supported.')
    try:
        root=ET.fromstring(text, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ValueError('Invalid XML. Make sure all tags are closed correctly.') from exc
    rectangles=list(root.iter('RectangleLabels'))
    images=list(root.iter('Image'))
    if root.tag!='View' or len(rectangles)!=1:
        raise ValueError('View must contain exactly one RectangleLabels element.')
    rect=rectangles[0]
    target=rect.get('toName','')
    matches=[image for image in images if image.get('name')==target]
    if len(matches)!=1 or not rect.get('name'):
        raise ValueError('Check that RectangleLabels name / toName correctly references the Image name.')
    value=matches[0].get('value','')
    if not re.fullmatch(r'\$[A-Za-z_][A-Za-z0-9_]*',value):
        raise ValueError('Image value must reference a single field, such as $image.')
    return root,rect,matches[0]


def parse_config(text):
    _,rect,image=xml_tree(text)
    labels=[{'name':label.get('value',''),'color':label.get('background','#22d3ee'),'description':''} for label in rect.findall('Label')]
    return LabelConfig(labels=labels,xml=text,from_name=rect.get('name'),to_name=image.get('name'),image_key=image.get('value')[1:])


def normalize_config(config=None):
    config=config or parse_config(DEFAULT_XML.read_text())
    root,rect,image=xml_tree(config.xml)
    # Derive export bindings from the supplied XML, never trust mismatched JSON bindings.
    for label in list(rect):
        if label.tag=='Label':
            rect.remove(label)
    for label in config.labels:
        rect.append(rect.makeelement('Label', {'value': label.name, 'background': label.color}))
    return LabelConfig(labels=config.labels,xml=ET.tostring(root,encoding='unicode'),from_name=rect.get('name'),to_name=image.get('name'),image_key=image.get('value')[1:]).model_dump()
