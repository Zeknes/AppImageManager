#!/bin/bash

# Ensure we are in the project root
cd "$(dirname "$0")"

# Check if Nuitka is installed
if ! python -c "import nuitka" &> /dev/null; then
    echo "Nuitka not found. Please install it first (e.g., via conda)."
    exit 1
fi

echo "Cleaning up previous build..."
rm -rf dist aim

echo "Building aim with Nuitka..."

# Build command
# Using --standalone and creating a custom onefile wrapper
# This avoids the Nuitka onefile bootstrap error while providing a single executable

python -m nuitka --standalone \
    --include-package=rich \
    --include-package=requests \
    --include-module=socket \
    --include-module=_socket \
    --output-dir=dist \
    --output-filename=aim.bin \
    src/aim.py

if [ $? -eq 0 ]; then
    echo "Nuitka build successful. Creating single-file executable..."
    
    # Create the single file wrapper
    cd dist
    
    # Create tarball of the dist folder
    tar -czf aim.tar.gz aim.dist
    
    # Calculate hash of the tarball to use for versioning the cache
    # This ensures that if we update the binary, it gets re-extracted
    if command -v md5sum >/dev/null 2>&1; then
        HASH=$(md5sum aim.tar.gz | cut -d' ' -f1)
    else
        HASH=$(date +%s) # Fallback
    fi
    
    # Create the wrapper script
    cat > aim << EOF
#!/bin/bash
# Self-extracting wrapper for aim

# Directory to extract to (unique per build hash)
CACHE_DIR="\$HOME/.cache/aim_dist_$HASH"

# If the specific cache dir doesn't exist, create it and extract
if [ ! -d "\$CACHE_DIR" ]; then
    mkdir -p "\$CACHE_DIR"
    
    # Find the start of the archive
    ARCHIVE_START=\$(awk '/^__ARCHIVE_BELOW__/ {print NR + 1; exit 0; }' "\$0")
    
    # Extract
    tail -n +\$ARCHIVE_START "\$0" | tar -xz -C "\$CACHE_DIR"
fi

# Run
exec "\$CACHE_DIR/aim.dist/aim.bin" "\$@"

exit 0

__ARCHIVE_BELOW__
EOF

    # Append the tarball
    cat aim.tar.gz >> aim
    chmod +x aim
    
    # Cleanup
    rm aim.tar.gz
    # rm -rf aim.dist # Optional: keep it for debugging
    
    echo "Build successful!"
    echo "Executable is at: dist/aim"
    echo "You can move this file anywhere (e.g. /usr/bin/aim)."
else
    echo "Build failed."
    exit 1
fi