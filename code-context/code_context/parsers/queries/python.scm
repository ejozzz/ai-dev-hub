(function_definition
  name: (identifier) @function.name) @function

(class_definition
  name: (identifier) @class.name) @class

(import_statement
  name: (dotted_name) @import.module) @import

(import_from_statement
  module_name: (dotted_name) @import.module) @import.from

(call
  function: (identifier) @call.name) @callsite

(call
  function: (attribute
    attribute: (identifier) @call.attr)) @callsite.attr
