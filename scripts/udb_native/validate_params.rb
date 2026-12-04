# frozen_string_literal: true
# Run INSIDE a copy of the UDB tree (bundle exec ruby validate_params.rb <udb_copy_root> NAME...).
# For each named parameter, calls UDB's own TopLevelDatabaseObject#validate (the check `./do test:schema` runs on every file),
# and records every error instead of stopping at the first. Two extra checks, beyond test:schema, are reported separately:
#   idl_type   UDB turns the schema into an IDL type (used by its generators)
#   condition  UDB builds the definedBy condition and asks if it is satisfiable
#   requirements  only when the file has a requirements block: UDB builds that condition (its idl() is compiled) and asks if it is satisfiable
# One JSON line per parameter on stdout. Nothing in the UDB tree is changed except its gen/ folder.
require "json"
require "pathname"
require "udb/resolver"
require "udb/architecture"

root = Pathname.new(ARGV.fetch(0)).realpath
names = ARGV[1..]
resolver = Udb::Resolver.new(root)
cfg_arch = resolver.cfg_arch_for("_")
names.each do |n|
  rec = { "name" => n }
  obj = cfg_arch.param(n)
  if obj.nil?
    rec["schema_check"] = "not loaded: UDB did not load a parameter with this name"
    puts rec.to_json
    next
  end
  begin
    obj.validate(resolver)
    rec["schema_check"] = "OK"
  rescue Exception => e
    rec["schema_check"] = "REJECTED: #{e.class}: #{e.message[0, 1500]}"
  end
  begin
    rec["idl_type"] = "OK: #{obj.idl_type.to_idl}"
  rescue Exception => e
    rec["idl_type"] = "FAILED: #{e.class}: #{e.message[0, 400]}"
  end
  begin
    sat = obj.defined_by_condition.satisfiable?
    rec["condition"] = sat ? "OK: satisfiable" : "FAILED: definedBy can never be true"
  rescue Exception => e
    rec["condition"] = "FAILED: #{e.class}: #{e.message[0, 400]}"
  end
  if obj.data.key?("requirements")
    begin
      sat = obj.requirements_condition.satisfiable?
      rec["requirements"] = sat ? "OK: satisfiable" : "FAILED: requirements can never be true"
    rescue Exception => e
      rec["requirements"] = "FAILED: #{e.class}: #{e.message[0, 400]}"
    end
  end
  puts rec.to_json
  $stdout.flush
end
