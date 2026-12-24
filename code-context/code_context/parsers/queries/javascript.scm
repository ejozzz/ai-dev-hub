(function_declaration
  name: (identifier) @function.name) @function

(class_declaration
  name: (identifier) @class.name) @class

(method_definition
  name: (property_identifier) @method.name) @method

(lexical_declaration
  (variable_declarator
    name: (identifier) @function.name
    value: (arrow_function))) @function.arrow

(lexical_declaration
  (variable_declarator
    name: (identifier) @function.name
    value: (function_expression))) @function.expr

(import_statement
  source: (string) @import.module) @import

(call_expression
  function: (identifier) @call.name) @callsite

(call_expression
  function: (member_expression
    property: (property_identifier) @call.attr)) @callsite.attr
