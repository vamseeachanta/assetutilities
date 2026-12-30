# ReportGen Module Documentation

Citation-enabled Markdown, Word and HTML inputs are documented in
[Report citation bindings](report-citations.md), including disclosure, provenance
and a worked formatting example.

## Core Module Files

1. **dom.py**
   - Purpose: Implements Document Object Model for report structure
   - Classes:
     - `Section`: Represents document sections with paragraphs
     - `DocumentDOM`: Holds one report and its current section
   - Usage: Central data structure for report content
   - Inputs: Configuration dictionary, text content, sympy expressions
   - Outputs: Structured document representation

2. **reportgen.py**
   - Purpose: Main report generation orchestrator
   - Key Patterns: Factory pattern for writer selection
   - Classes:
     - `ReportFormat`: Enum for supported formats
     - `ReportGenerator`: Main generator class
   - Usage: Entry point for report generation
   - Inputs: Configuration dictionary
   - Outputs: Markdown, Word and HTML reports

3. **writers.py**
   - Purpose: Writer implementations for different output formats
   - Key Patterns: Registry pattern, Template method pattern
   - Classes:
     - `ReportWriterRegistry`: Writer registration
     - `ReportWriter`: Abstract base class
     - `DefaultMDWriter`: Markdown writer
     - `DefaultDOCXWriter`: Word document writer
     - `DefaultHTMLWriter`: HTML writer
   - Usage: Converts DOM to specific output formats
   - Inputs: DocumentDOM instance
   - Outputs: Markdown, Word and HTML files

4. **decorator.py**
   - Purpose: Function documentation decorator
   - Key Patterns: Decorator pattern
   - Functions: `explain_function` decorator
   - Usage: Automatically documents function execution
   - Inputs: Function metadata, arguments
   - Outputs: Formatted documentation in report

## Configuration File

### Base Configuration
Located at: `/src/assetutilities/base_configs/modules/reportgen/reportgen.yml`

### override configuration 

sample located at ``/tests/modules/reportgen/reportgen-cfg-20in-md.yml``

# How to Invoke
1. Client Implementation (sympy_function_1.py)

```
from assetutilities.common.reportgen.reportgen import ReportGenerator
from assetutilities.common.reportgen.decorator import explain_function

# Initialize generator
generator = ReportGenerator()
generator.initialize_from_config(config)

# Use decorator for automatic documentation
@explain_function(purpose="Calculate something")
def my_function():
    # function code
    pass

my_function()

# Add content directly
generator.dom.add_paragraph("Some content")
generator.flush_report()
```

2. Module Implementation

``python -m assetutilities config.yml``

## Where decorated calls go

Successful initialization selects the report in the current context. Calling
`generator.dom.select()`, adding a section or switching sections also selects
it. Constructing a generator or rejecting its configuration leaves the
selection unchanged.

Appending a paragraph or a SymPy expression can create a default section
without selecting the report. A worker that adds an expression to one report
can therefore send later decorated checks to the next selected report.
`add_sympy_expression(text, expr)` takes a UTF-8 string (which may be empty)
and a SymPy expression. Symbols with unknown values are allowed. Known
non-real or non-finite expressions, explicit imaginary units, infinities,
NaN and malformed Unicode are rejected before either paragraph is added.

`@explain_function()` uses the local selection first. A worker without one
uses the most recently selected report. Before the first selection, calls
go to a shared temporary document. A trial call leaves the worker free to
follow the first configured report. The trial stays out of that report.

For one shared report, select the section before submitting work and wait for
all calls to finish before flushing. A reused worker follows later selections
until it selects its own report. When several reports run concurrently, call
`generator.dom.select()` in each task before its decorated checks.

# Implementation Flow

## Client Implementation Flow
1. Client creates ReportGenerator instance
2. Initializes from config
3. Adds content via:
   1. Decorator on functions
   2. Direct DOM manipulation
4. Calls flush_report() to generate output
5. Writer handles output generation

## Module Implementation Flow
1. Engine loads config
2. Creates ReportGenerator
3. Configures DOM from config
4. Creates appropriate writer
5. Generates output files

# Sequence Diagrams
Client Implementation Flow

```mermaid 
sequenceDiagram
    participant Client
    participant ReportGenerator
    participant DOM
    participant Writer

    Client->>ReportGenerator: initialize_from_config()
    ReportGenerator->>DOM: load_config() on a new document
    ReportGenerator->>Writer: initialize configured writer if requested
    ReportGenerator->>DOM: select() after successful setup
    
    alt Using Decorator
        Client->>DOM: @explain_function
        DOM->>DOM: add_paragraph()
    else Direct Usage
        Client->>DOM: add_paragraph()
    end

    Client->>ReportGenerator: flush_report()
    ReportGenerator->>Writer: create default writer if needed
    Writer->>Writer: flush()
```

```mermaid 
sequenceDiagram
    participant CLI
    participant Engine
    participant ReportGen
    participant DOM
    participant Writer

    CLI->>Engine: engine(config)
    Engine->>ReportGen: run(config)
    ReportGen->>DOM: load_config() on a new document
    ReportGen->>Writer: initialize configured writer if requested
    ReportGen->>DOM: select() after successful setup
    ReportGen->>Writer: create default writer if needed
    Writer->>Writer: flush()
    Writer-->>CLI: Generated files
```

## Key Features
- Separate documents for independent generators
- Pluggable writer implementations
- Function documentation decorator
- Support for markdown tables
- Support for SymPy expressions
- Configurable section structure
- Multiple output formats (MD, DOCX, HTML)

## Continual improvement

Keep the client examples and worker tests in sync as report writers evolve.
